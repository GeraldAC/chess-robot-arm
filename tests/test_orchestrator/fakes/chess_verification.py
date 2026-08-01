"""Doble de prueba de chess_verification (M9). Ver nota en chess_calibration.py."""

from dataclasses import dataclass
from typing import Literal


class VerificationCaptureError(Exception):
    pass


class PhysicalStateMismatchError(Exception):
    def __init__(self, message: str, result=None):
        super().__init__(message)
        self.result = result


@dataclass(frozen=True)
class VerificationConfig:
    max_capture_retries: int = 3
    max_mismatch_retries: int = 1
    retry_backoff_s: float = 0.5
    confidence_threshold: float = 0.5


@dataclass(frozen=True)
class VerificationResult:
    status: str
    mismatches: tuple = ()
    capture_attempts: int = 1
    mismatch_attempts: int = 0
    vision_input: object = None


# Controles de test: qué debe hacer la próxima llamada a verify_move.
_NEXT_OUTCOME = {"value": "MATCH"}  # "MATCH" | "CAPTURE_ERROR" | "MISMATCH"


def force_next_outcome(outcome: Literal["MATCH", "CAPTURE_ERROR", "MISMATCH"]) -> None:
    _NEXT_OUTCOME["value"] = outcome


def verify_move(
    expected_matrix, frame_provider, piece_model, orientation, side_to_move, config
) -> VerificationResult:
    outcome = _NEXT_OUTCOME["value"]
    _NEXT_OUTCOME["value"] = "MATCH"  # se resetea sola tras cada llamada
    if outcome == "CAPTURE_ERROR":
        raise VerificationCaptureError("captura simulada fallida")
    if outcome == "MISMATCH":
        result = VerificationResult(status="MISMATCH", mismatches=(("e4", "wP", None),))
        raise PhysicalStateMismatchError("estado físico no coincide", result=result)
    return VerificationResult(status="MATCH")


def diff_matrices(expected, actual):
    return []
