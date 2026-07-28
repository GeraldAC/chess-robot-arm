"""chess_orchestrator — M10, Orquestador / Comunicación.

Ver ``M10_SPEC.md`` para el diseño completo. Esto es la superficie
pública mínima del paquete (análogo a los ``__init__.py`` de M0-M9).
"""

from .config import M10Config
from .errors import GameAbortedError, OrchestratorError, SessionSetupError
from .game_loop import GameResult, run_game
from .home_pose import HOME_POSE_KEY, derive_home_pose, inject_home_pose
from .human_interface import ConsoleHumanInterface, HumanInterface
from .inventory import SpareQueenInventory, SpareQueenUnavailableError
from .ports import OrchestratorPorts, default_ports

__all__ = [
    "HOME_POSE_KEY",
    "ConsoleHumanInterface",
    "GameAbortedError",
    "GameResult",
    "HumanInterface",
    "M10Config",
    "OrchestratorError",
    "OrchestratorPorts",
    "SessionSetupError",
    "SpareQueenInventory",
    "SpareQueenUnavailableError",
    "default_ports",
    "derive_home_pose",
    "inject_home_pose",
    "run_game",
]
