"""chess_orchestrator.session — Fase 0 (setup) y Fase 2 (cierre).

Ver M10_SPEC.md §4.1 y §4.4.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import chess

from .config import M10Config
from .errors import SessionSetupError
from .home_pose import HOME_POSE_KEY, derive_home_pose, inject_home_pose
from .human_interface import HumanInterface
from .inventory import SpareQueenInventory
from .ports import OrchestratorPorts
from .shims import (
    ActuatorConfig,
    ArmWaypoint,
    CalibrationSessionNotFoundError,
    GripperAction,
    VerificationConfig,
    WaypointKind,
)


@dataclass
class SessionContext:
    config: M10Config
    ports: OrchestratorPorts
    human: HumanInterface
    calibration_map: dict
    joint_map: Any
    orientation: Any
    engine: Any
    board: chess.Board
    inventory: SpareQueenInventory
    actuator_config: ActuatorConfig
    verification_config: VerificationConfig


def _home_waypoint(joint_map: Any):
    """Construye la ``ArmTrajectory`` de un único waypoint hacia
    ``HOME_POSE``.

    ⚠️ Depende de que ``HOME_POSE_KEY`` exista en ``joint_map`` (ver
    riesgo abierto en ``home_pose.inject_home_pose`` / M10_SPEC.md §3).
    ``ArmWaypoint``/``GripperAction``/``WaypointKind`` se resuelven vía
    ``shims`` (imports defensivos, ver ese módulo).
    """
    solution = joint_map[HOME_POSE_KEY]
    return [
        ArmWaypoint(
            location=HOME_POSE_KEY,
            joint_angles=solution.transit,
            gripper=GripperAction.OPEN,
            kind=WaypointKind.TRANSIT,
        )
    ]


def move_to_home(ctx: SessionContext) -> None:
    trajectory = _home_waypoint(ctx.joint_map)
    ctx.ports.execute_trajectory(
        trajectory,
        ctx.ports.actuator_driver,
        ctx.ports.actuator_calibration,
        ctx.actuator_config,
    )


def _validate_home_pose_empirically(ctx: SessionContext) -> None:
    """Chequeo de una sola vez (M10_SPEC.md §3): con el brazo en
    ``HOME_POSE``, se captura un frame y se pide confirmación visual
    humana de que la cámara ve el tablero completo, sin oclusión ni
    sombra del brazo. No hay recuperación automática si falla — ajustar
    ``safe_view_margin_mm``/``reference_edge`` y reintentar el setup."""
    ctx.ports.fetch_frame(ctx.config.esp32_cam_url, 5.0)
    ctx.human.wait_for_confirmation(
        "Brazo en HOME_POSE. Verificá visualmente que la cámara ve el "
        "tablero completo, sin sombras ni oclusión del brazo."
    )


def setup_session(
    config: M10Config, ports: OrchestratorPorts, human: HumanInterface
) -> SessionContext:
    """Fase 0 completa (M10_SPEC.md §4.1).

    Lanza ``SessionSetupError`` ante cualquier fallo no recuperable —
    bloquea el arranque, no es un error de partida en curso.
    """
    human.notify("Probando conexión con la ESP32-CAM...")
    try:
        ports.fetch_frame(config.esp32_cam_url, 5.0)
    except Exception as exc:  # VisionError base (M10_SPEC.md §0)
        raise SessionSetupError(f"No se pudo conectar a la ESP32-CAM: {exc}") from exc

    human.wait_for_confirmation(
        "Antes de abrir el puerto Serial: confirmá que el brazo está vacío "
        "y en reposo (riesgo de reset por DTR, M10_SPEC.md §8)."
    )

    try:
        calibration_map = ports.load_calibration_session(
            config.calibration_session_path
        )
    except CalibrationSessionNotFoundError as exc:
        raise SessionSetupError(
            "No hay sesión de calibración vigente. Ejecutá "
            f"'uv run chess-calibration ...' antes de reintentar. ({exc})"
        ) from exc

    home_pose = derive_home_pose(
        calibration_map,
        reference_edge=config.reference_edge,
        safe_view_margin_mm=config.safe_view_margin_mm,
        travel_height_mm=config.home_travel_height_mm,
    )
    calibration_map = inject_home_pose(calibration_map, home_pose)

    try:
        joint_map = ports.load_joint_map_session(config.joint_map_session_path)
        if HOME_POSE_KEY not in joint_map:
            raise KeyError(HOME_POSE_KEY)
    except Exception:  # noqa: BLE001
        try:
            joint_map = ports.build_joint_map(calibration_map)
        except Exception as exc:
            raise SessionSetupError(
                f"No se pudo construir el JointMap (incl. HOME_POSE): {exc}"
            ) from exc
        ports.save_joint_map_session(joint_map, config.joint_map_session_path)

    engine = ports.init_engine(config.stockfish_path)
    board = chess.Board()

    ctx = SessionContext(
        config=config,
        ports=ports,
        human=human,
        calibration_map=calibration_map,
        joint_map=joint_map,
        orientation=None,
        engine=engine,
        board=board,
        inventory=SpareQueenInventory(),
        actuator_config=ActuatorConfig(
            serial_port=config.serial_port,
            baudrate=config.actuator_baudrate,
            ack_timeout_s=config.actuator_ack_timeout_s,
            max_retries=config.actuator_max_retries,
            retry_backoff_s=config.actuator_retry_backoff_s,
            max_joint_speed_deg_s=config.actuator_max_joint_speed_deg_s,
            gripper_settle_s=config.actuator_gripper_settle_s,
            first_move_settle_s=config.actuator_first_move_settle_s,
        ),
        verification_config=VerificationConfig(
            max_capture_retries=config.verification_max_capture_retries,
            max_mismatch_retries=config.verification_max_mismatch_retries,
            retry_backoff_s=config.verification_retry_backoff_s,
            confidence_threshold=config.verification_confidence_threshold,
        ),
    )

    try:
        move_to_home(ctx)
    except Exception as exc:
        raise SessionSetupError(
            f"No se pudo mover el brazo a HOME_POSE: {exc}"
        ) from exc

    _validate_home_pose_empirically(ctx)

    human.wait_for_confirmation(
        "Colocá el tablero en posición inicial para calibrar orientación."
    )
    frame = ports.fetch_frame(config.esp32_cam_url, 5.0)
    try:
        ctx.orientation = ports.calibrate_orientation(frame, ports.piece_model)
    except Exception as exc:  # OrientationAmbiguousError
        raise SessionSetupError(f"Fallo al calibrar orientación: {exc}") from exc

    return ctx


def teardown_session(ctx: SessionContext) -> None:
    """Fase 2 (M10_SPEC.md §4.4). No propaga excepciones — es un mejor
    esfuerzo de cierre, ya sea tras una partida terminada o un aborto."""
    try:
        move_to_home(ctx)
    except Exception as exc:  # noqa: BLE001
        ctx.human.notify(
            f"Aviso: no se pudo llevar el brazo a HOME_POSE al cerrar: {exc}"
        )
    try:
        ctx.engine.quit()
    except Exception as exc:  # noqa: BLE001
        ctx.human.notify(f"Aviso: fallo al cerrar el engine: {exc}")
