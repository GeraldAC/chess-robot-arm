"""chess_orchestrator.shims — imports defensivos de tipos/errores de M0-M9.

chess_orchestrator necesita atrapar (y a veces inspeccionar, p. ej.
``exc.result.mismatches``) las excepciones documentadas en los
``M*_SPEC_M10.md``. Se centraliza acá el riesgo de que los paths de
import reales difieran de lo documentado (ninguno fue confirmado contra
el código real de M0-M9 en este entorno de desarrollo, salvo
``chess_vision.camera_capture.fetch_frame`` — ver M10_SPEC.md §0 e
``info_adicional.md``).

Si un import real falla, se usa un placeholder local **exclusivamente**
para poder desarrollar/testear ``chess_orchestrator`` de forma aislada
sin el resto del repo instalado. En producción, con el repo real en el
PYTHONPATH, estos imports deben resolver a las clases reales — un
placeholder nunca es lanzado por código real, así que si algo aquí cae
en el fallback, es una señal de que el path de import está mal y hay
que corregirlo (no un bug silencioso de lógica).

⚠️ Pendiente explícito (M10_SPEC.md §10): confirmar cada uno de estos
paths contra el código real de M0-M9 antes de integrar en producción.
"""

from __future__ import annotations

from dataclasses import dataclass as _dataclass


def _fallback(name: str, bases: tuple = (Exception,)) -> type:
    return type(name, bases, {})


# --- M0: chess_calibration ---------------------------------------------
try:
    from chess_calibration import ArmPoint  # type: ignore
except ImportError:  # pragma: no cover - fallback de desarrollo

    @_dataclass(frozen=True)
    class ArmPoint:  # type: ignore[no-redef]
        x_mm: float
        y_mm: float
        z_mm: float


try:
    from chess_calibration import CalibrationSessionNotFoundError  # type: ignore
except ImportError:  # pragma: no cover
    CalibrationSessionNotFoundError = _fallback("CalibrationSessionNotFoundError")


# --- M2/3 + M1: chess_vision ---------------------------------------------
try:
    from chess_vision.vision_types import (  # type: ignore
        OrientationAmbiguousError,
        VisionError,
    )
except ImportError:  # pragma: no cover
    VisionError = _fallback("VisionError")
    OrientationAmbiguousError = _fallback("OrientationAmbiguousError", (VisionError,))


# --- M4/5: chess_brain -----------------------------------------------------
try:
    from chess_brain import EngineError, IllegalStateError  # type: ignore
except ImportError:  # pragma: no cover
    EngineError = _fallback("EngineError")
    IllegalStateError = _fallback("IllegalStateError")


# --- M6: chess_planner ------------------------------------------------------
try:
    from chess_planner import UnsupportedPromotionError  # type: ignore
except ImportError:  # pragma: no cover
    UnsupportedPromotionError = _fallback("UnsupportedPromotionError")


# --- M7: chess_kinematics ---------------------------------------------------
try:
    from chess_kinematics import (  # type: ignore
        JointMapSessionNotFoundError,
        UnreachableLocationError,
    )
except ImportError:  # pragma: no cover
    UnreachableLocationError = _fallback("UnreachableLocationError")
    JointMapSessionNotFoundError = _fallback("JointMapSessionNotFoundError")


try:
    from chess_kinematics import (  # type: ignore
        ArmWaypoint,
        GripperAction,
        WaypointKind,
    )
except ImportError:  # pragma: no cover
    from enum import Enum as _Enum

    class GripperAction(str, _Enum):  # type: ignore[no-redef]
        OPEN = "OPEN"
        CLOSE = "CLOSE"
        HOLD = "HOLD"

    class WaypointKind(str, _Enum):  # type: ignore[no-redef]
        TRANSIT = "TRANSIT"
        GRASP = "GRASP"

    @_dataclass(frozen=True)
    class ArmWaypoint:  # type: ignore[no-redef]
        location: str
        joint_angles: object
        gripper: GripperAction
        kind: WaypointKind


# --- M8: chess_actuators -----------------------------------------------------
try:
    from chess_actuators import ActuatorConfig, TrajectoryExecutionError  # type: ignore
except ImportError:  # pragma: no cover

    TrajectoryExecutionError = _fallback("TrajectoryExecutionError")

    @_dataclass
    class ActuatorConfig:  # type: ignore[no-redef]
        serial_port: str
        baudrate: int = 115200
        ack_timeout_s: float = 0.5
        max_retries: int = 3
        retry_backoff_s: float = 0.1
        max_joint_speed_deg_s: float = 60.0
        gripper_settle_s: float = 0.4
        first_move_settle_s: float = 2.0


# --- M9: chess_verification --------------------------------------------------
try:
    from chess_verification import (  # type: ignore
        PhysicalStateMismatchError,
        VerificationCaptureError,
        VerificationConfig,
    )
except ImportError:  # pragma: no cover

    VerificationCaptureError = _fallback("VerificationCaptureError")
    PhysicalStateMismatchError = _fallback("PhysicalStateMismatchError")

    @_dataclass
    class VerificationConfig:  # type: ignore[no-redef]
        max_capture_retries: int = 3
        max_mismatch_retries: int = 1
        retry_backoff_s: float = 0.5
        confidence_threshold: float = 0.5
