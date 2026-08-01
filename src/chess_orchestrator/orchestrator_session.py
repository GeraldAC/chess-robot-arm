"""Bootstrap de sesión y helpers de bajo nivel de chess_orchestrator (M10).

Ver M10_SPEC.md §6 (bootstrap) y §7.1 (captura con reintento).
"""

from __future__ import annotations

import time
from collections.abc import Callable

import chess

from chess_actuators import (
    ActuatorCalibrationNotFoundError,
    ActuatorConnectionError,
    SerialActuatorDriver,
    SimulatedActuatorDriver,
    execute_trajectory,
    load_actuator_calibration,
)
from chess_brain import EngineError, VisionInput, init_engine
from chess_calibration import CalibrationSessionNotFoundError, load_calibration_session
from chess_kinematics import (
    ArmTrajectory,
    ArmWaypoint,
    GripperAction,
    JointMapSessionNotFoundError,
    UnreachableLocationError,
    WaypointKind,
    build_joint_map,
    load_joint_map_session,
    save_joint_map_session,
)
from chess_vision.camera_capture import fetch_frame  # no exportado aún en

# chess_vision/__init__.py — importado por ruta interna, ver
# M1_SPEC_M10.md y M10_SPEC.md §2.3.
from chess_vision.pipeline import calibrate_orientation, process_frame
from chess_vision.vision_types import OrientationAmbiguousError, VisionError

from .orchestrator_types import (
    HOME_LOCATION,
    Color,
    OrchestratorStatus,
    SessionBootstrapError,
    SessionConfig,
    SessionContext,
)


def color_str(color: bool) -> Color:
    """chess.WHITE == True, chess.BLACK == False (python-chess)."""
    return "w" if color else "b"


def make_frame_provider(config: SessionConfig) -> Callable[[], object]:
    """RawFrame provider real de producción: descarga un frame JPEG de la
    ESP32-CAM. `fetch_frame` lanza `VisionError` (base) ante fallos de
    red/decodificación — ver el gap documentado en M10_SPEC.md §2.3."""

    def _provider():
        return fetch_frame(config.esp32_cam_url)

    return _provider


def capture_with_retry(ctx: SessionContext, side_to_move: Color) -> VisionInput:
    """Lee el tablero reintentando ante cualquier `VisionError` (no solo
    `BoardNotFoundError`/`LowConfidenceDetectionError`) hasta
    `human_capture_config.max_capture_retries`. Ver M10_SPEC.md §7.1.

    Se usa exclusivamente para el turno humano: `verify_move` (M9) ya
    implementa su propia política de reintento equivalente para el turno
    del robot (ver M10_SPEC.md §2.3, nota sobre el gap de M1).

    Propaga la última `VisionError` si se agotan los reintentos — el
    llamador (orchestrator_loop) la traduce a PauseContext.
    """
    frame_provider = make_frame_provider(ctx.config)
    cfg = ctx.config.human_capture_config
    last_error: VisionError | None = None

    attempts = cfg.max_capture_retries + 1
    for attempt in range(attempts):
        try:
            frame = frame_provider()
            return process_frame(
                frame,
                ctx.config.piece_model_path,
                ctx.orientation,
                side_to_move,
                confidence_threshold=cfg.confidence_threshold,
            )
        except VisionError as exc:  # base amplia a propósito, ver docstring
            last_error = exc
            if attempt < attempts - 1:
                time.sleep(cfg.retry_backoff_s)

    assert last_error is not None
    raise last_error


def move_to_home(ctx: SessionContext) -> None:
    """Envía el brazo a la pose HOME (M10_SPEC.md §3): despeja la cámara
    antes de invocar `verify_move`, y sirve de pose de espera/parking al
    inicio y fin de sesión.

    (!) Supuesto sin confirmar contra el código real de chess_kinematics:
    se asume que `LocationSolution` expone un atributo `.transit` de tipo
    `JointAngles` (coherente con "resuelve IK ... variantes grasp +
    transit", M7_SPEC_M10.md §1). Verificar antes de integrar.
    """
    solution = ctx.joint_map[HOME_LOCATION]
    trajectory: ArmTrajectory = [
        ArmWaypoint(
            location=HOME_LOCATION,
            joint_angles=solution.transit,
            gripper=GripperAction.HOLD,
            kind=WaypointKind.TRANSIT,
        )
    ]
    execute_trajectory(
        trajectory, ctx.driver, ctx.actuator_calibration, ctx.config.actuator_config
    )


def bootstrap_session(config: SessionConfig) -> SessionContext:
    """Orden estricto de M10_SPEC.md §6. Cada paso depende del anterior;
    cualquier fallo -> `SessionBootstrapError` (fail-fast, sin
    recuperación automática porque todavía no hay partida que preservar).
    """
    # 1. Calibración (M0)
    try:
        calibration_map = load_calibration_session(config.calibration_session_path)
    except CalibrationSessionNotFoundError as exc:
        raise SessionBootstrapError("calibracion", exc) from exc

    # 2. Mapa articular (M7): reusar si existe, construir si no.
    try:
        joint_map = load_joint_map_session(config.joint_map_session_path)
    except JointMapSessionNotFoundError:
        try:
            joint_map = build_joint_map(calibration_map)
        except UnreachableLocationError as exc:
            raise SessionBootstrapError("mapa_articular", exc) from exc
        save_joint_map_session(joint_map, config.joint_map_session_path)

    if HOME_LOCATION not in joint_map:
        raise SessionBootstrapError(
            "mapa_articular",
            f"Falta la ubicación '{HOME_LOCATION}' en el JointMap — requiere "
            "extender M0 (medición) y M7 (validación de conteo de claves), "
            "ver M10_SPEC.md §3.",
        )

    # 3. Calibración de actuadores (M8, propiedad de hardware)
    try:
        actuator_calibration = load_actuator_calibration(
            config.actuator_calibration_path
        )
    except ActuatorCalibrationNotFoundError as exc:
        raise SessionBootstrapError("calibracion_actuadores", exc) from exc

    # 4. Conexión del brazo (M8) — una única vez por sesión, ver §2.4.
    try:
        if config.serial_port is not None:
            driver = SerialActuatorDriver(config.serial_port)
        else:
            driver = SimulatedActuatorDriver()
        driver.connect()
    except ActuatorConnectionError as exc:
        raise SessionBootstrapError("conexion_actuadores", exc) from exc

    # 5. Orientación (M2/3) — tablero en posición inicial (responsabilidad
    # del operador, no verificable por software más allá de esto).
    try:
        frame = make_frame_provider(config)()
        orientation = calibrate_orientation(frame, config.piece_model_path)
    except (VisionError, OrientationAmbiguousError) as exc:
        raise SessionBootstrapError("orientacion", exc) from exc

    # 6. Motor (M4/5)
    try:
        engine = init_engine(config.stockfish_path)
    except EngineError as exc:
        raise SessionBootstrapError("motor", exc) from exc

    board = chess.Board()
    # 8. Estado inicial según asignación de color (M10_SPEC.md §2.1): la
    # condición del loop es siempre "board.turn == robot_color", así que
    # si el robot abre, el primer turno cae naturalmente en ENGINE_THINKING
    # sin necesitar ningún caso especial.
    initial_status = (
        OrchestratorStatus.ENGINE_THINKING
        if color_str(board.turn) == config.robot_color
        else OrchestratorStatus.WAITING_HUMAN_MOVE
    )

    ctx = SessionContext(
        config=config,
        board=board,
        orientation=orientation,
        joint_map=joint_map,
        actuator_calibration=actuator_calibration,
        driver=driver,
        engine=engine,
        status=initial_status,
    )

    # 7. Pose inicial
    move_to_home(ctx)
    return ctx
