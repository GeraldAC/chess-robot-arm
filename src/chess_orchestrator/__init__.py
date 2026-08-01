"""chess_orchestrator (M10) — Orquestador / comunicación.

Ver M10_SPEC.md. Superficie pública estable para quien integre este
paquete (p. ej. una futura UI que reemplace el prompt de consola v1 de
`orchestrator_recovery.console_resolve_pause`).
"""

from .orchestrator_loop import play_turn_engine, play_turn_human, run_game
from .orchestrator_recovery import apply_recovery_action, console_resolve_pause
from .orchestrator_session import bootstrap_session
from .orchestrator_types import (
    HOME_LOCATION,
    HumanCaptureConfig,
    OrchestratorError,
    OrchestratorStatus,
    PauseContext,
    PauseReason,
    SessionBootstrapError,
    SessionConfig,
    SessionContext,
)

__all__ = [
    "HOME_LOCATION",
    "HumanCaptureConfig",
    "OrchestratorError",
    "OrchestratorStatus",
    "PauseContext",
    "PauseReason",
    "SessionBootstrapError",
    "SessionConfig",
    "SessionContext",
    "apply_recovery_action",
    "bootstrap_session",
    "console_resolve_pause",
    "play_turn_engine",
    "play_turn_human",
    "run_game",
]
