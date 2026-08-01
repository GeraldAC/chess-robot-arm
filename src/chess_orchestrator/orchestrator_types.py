"""Contratos internos de chess_orchestrator (M10).

Ver M10_SPEC.md §4. Este archivo es el "vocabulario" de M10: estados de
la máquina, configuración de sesión, contexto de pausa/intervención y
las excepciones propias del módulo. Las únicas dependencias externas
son tipos de datos simples (dataclasses) de M8/M9 usados como campos de
`SessionConfig` — no hay lógica de esos módulos importada aquí.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Literal

import chess
from chess.engine import SimpleEngine

from chess_actuators import ActuatorCalibration, ActuatorConfig, ActuatorDriver
from chess_kinematics import JointMap
from chess_verification import VerificationConfig
from chess_vision.vision_types import Orientation

Color = Literal["w", "b"]
RecoveryAction = Literal[
    "reintentar_motor",
    "reverificar",
    "reintentar_lectura",
    "abortar",
]


class OrchestratorStatus(str, Enum):
    """Ver M10_SPEC.md §4.2 y el diagrama de estados."""

    BOOTSTRAPPING = "BOOTSTRAPPING"
    WAITING_HUMAN_MOVE = "WAITING_HUMAN_MOVE"
    READING_HUMAN_MOVE = "READING_HUMAN_MOVE"
    ENGINE_THINKING = "ENGINE_THINKING"
    PLANNING_ROBOT_MOVE = "PLANNING_ROBOT_MOVE"
    EXECUTING_ROBOT_MOVE = "EXECUTING_ROBOT_MOVE"
    VERIFYING_ROBOT_MOVE = "VERIFYING_ROBOT_MOVE"
    PAUSED_INTERVENTION = "PAUSED_INTERVENTION"
    GAME_OVER = "GAME_OVER"
    ABORTED = "ABORTED"


# Estados en los que el super-loop (orchestrator_loop.run_game) despacha
# a una función de turno completa. Los demás son sub-estados transitorios
# que las funciones de turno usan solo para observabilidad/logging.
DISPATCH_STATUSES = frozenset(
    {
        OrchestratorStatus.WAITING_HUMAN_MOVE,
        OrchestratorStatus.ENGINE_THINKING,
        OrchestratorStatus.PAUSED_INTERVENTION,
    }
)

TERMINAL_STATUSES = frozenset(
    {OrchestratorStatus.GAME_OVER, OrchestratorStatus.ABORTED}
)

# game_status de MoveResult (chess_brain) que terminan la partida.
TERMINAL_GAME_RESULTS = frozenset({"checkmate", "stalemate", "draw"})


class PauseReason(str, Enum):
    """Ver M10_SPEC.md §4.4 / §9.2 (tabla de acciones por motivo)."""

    ENGINE_FAILURE = "ENGINE_FAILURE"
    UNSUPPORTED_PROMOTION = "UNSUPPORTED_PROMOTION"
    TRAJECTORY_FAILURE = "TRAJECTORY_FAILURE"
    PHYSICAL_MISMATCH = "PHYSICAL_MISMATCH"
    VERIFICATION_CAPTURE_FAILURE = "VERIFICATION_CAPTURE_FAILURE"
    HUMAN_CAPTURE_FAILURE = "HUMAN_CAPTURE_FAILURE"
    ILLEGAL_HUMAN_STATE = "ILLEGAL_HUMAN_STATE"


# Tabla de acciones disponibles por motivo de pausa — M10_SPEC.md §9.2.
# Única fuente de verdad: orchestrator_recovery.apply_recovery_action debe
# rechazar cualquier acción que no esté aquí para el motivo actual.
_ACTIONS_BY_REASON: dict[PauseReason, tuple[RecoveryAction, ...]] = {
    PauseReason.ENGINE_FAILURE: ("reintentar_motor", "abortar"),
    PauseReason.UNSUPPORTED_PROMOTION: ("abortar",),
    PauseReason.TRAJECTORY_FAILURE: ("reverificar", "abortar"),
    PauseReason.PHYSICAL_MISMATCH: ("reverificar", "abortar"),
    PauseReason.VERIFICATION_CAPTURE_FAILURE: ("reverificar", "abortar"),
    PauseReason.HUMAN_CAPTURE_FAILURE: ("reintentar_lectura", "abortar"),
    PauseReason.ILLEGAL_HUMAN_STATE: ("reintentar_lectura", "abortar"),
}


@dataclass(frozen=True)
class PauseContext:
    """Lo que se expone a la interfaz de operador (CLI en v1) cuando el
    Orquestador entra en PAUSED_INTERVENTION. Ver M10_SPEC.md §9."""

    reason: PauseReason
    message: str
    diagnostic: Any | None = None
    available_actions: tuple[RecoveryAction, ...] = field(default_factory=tuple)

    @classmethod
    def create(
        cls, reason: PauseReason, message: str, diagnostic: Any | None = None
    ) -> PauseContext:
        return cls(
            reason=reason,
            message=message,
            diagnostic=diagnostic,
            available_actions=_ACTIONS_BY_REASON[reason],
        )


@dataclass(frozen=True)
class HumanCaptureConfig:
    """Análogo a los campos de captura de VerificationConfig (M9), pero
    sin max_mismatch_retries: no existe un 'estado esperado' contra el
    cual comparar la jugada del humano. Ver M10_SPEC.md §2.3 y §4.3."""

    max_capture_retries: int = 3
    retry_backoff_s: float = 0.5
    confidence_threshold: float = 0.5


@dataclass(frozen=True)
class SessionConfig:
    """Ver M10_SPEC.md §4.1. Sin defaults en los campos que no tienen un
    valor plausible fuera del contexto de cada usuario/mesa (mismo
    criterio que M0 con `--square-size-mm`)."""

    robot_color: Color

    calibration_session_path: str
    joint_map_session_path: str
    actuator_calibration_path: str

    esp32_cam_url: str
    piece_model_path: str

    stockfish_path: str

    think_time_s: float = 1.0
    serial_port: str | None = None
    actuator_config: ActuatorConfig = field(default_factory=ActuatorConfig)
    verification_config: VerificationConfig = field(default_factory=VerificationConfig)
    human_capture_config: HumanCaptureConfig = field(default_factory=HumanCaptureConfig)
    expected_square_size_mm: float | None = None


# Ubicación adicional requerida por M10_SPEC.md §3 (pose de verificación/
# home) que no ocluye la cámara. Requiere que CalibrationMap/JointMap
# incluyan esta clave — cambio de integración pendiente en M0/M7, ver §3
# y §13 del SPEC. bootstrap_session valida su presencia explícitamente
# en vez de fallar con un KeyError críptico más adelante.
HOME_LOCATION: Literal["HOME"] = "HOME"


@dataclass
class SessionContext:
    """Estado vivo de una partida (M10_SPEC.md §5). A diferencia del
    resto de dataclasses del proyecto, es mutable a propósito: representa
    el estado de una sesión en curso, no un contrato de datos inmutable
    entre módulos."""

    config: SessionConfig
    board: chess.Board
    orientation: Orientation
    joint_map: JointMap
    actuator_calibration: ActuatorCalibration
    driver: ActuatorDriver
    engine: SimpleEngine
    status: OrchestratorStatus
    spare_queens_remaining: dict[Color, int] = field(
        default_factory=lambda: {"w": 1, "b": 1}
    )
    pause: PauseContext | None = None
    last_move_result: Any | None = None


class OrchestratorError(Exception):
    """Clase base de errores de contrato de chess_orchestrator."""


class SessionBootstrapError(OrchestratorError):
    """Fallo durante el bootstrap de sesión (M10_SPEC.md §6), antes de que
    exista una partida en curso. No es recuperable dentro del mismo
    proceso — requiere intervención externa y reiniciar orchestrator_main.
    """

    def __init__(self, step: str, cause: Exception | str):
        self.step = step
        self.cause = cause
        super().__init__(f"Fallo de bootstrap en '{step}': {cause}")
