"""chess_verification (M9): verificación post-movimiento del estado
físico del tablero contra el estado esperado. Ver M9_SPEC.md.

Igual que en los módulos anteriores, esta superficie pública es el
único contrato que el futuro Orquestador (M10) debería asumir estable.
"""

from chess_verification.verification_core import diff_matrices, verify_move
from chess_verification.verification_types import (
    PhysicalStateMismatchError,
    SquareMismatch,
    VerificationCaptureError,
    VerificationConfig,
    VerificationError,
    VerificationResult,
    VerificationStatus,
)

__all__ = [
    "PhysicalStateMismatchError",
    "SquareMismatch",
    "VerificationCaptureError",
    "VerificationConfig",
    "VerificationError",
    "VerificationResult",
    "VerificationStatus",
    "diff_matrices",
    "verify_move",
]
