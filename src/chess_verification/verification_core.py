"""Núcleo de chess_verification (M9): comparación de estado físico
esperado vs. real, con política de reintentos diferenciada por tipo de
fallo. Ver M9_SPEC.md §2 y §4.2 para el contrato completo.

PRECONDICIÓN DEL MÓDULO (M9_SPEC.md §2.3): quien invoque verify_move
(el Orquestador, M10) debe garantizar que el brazo está en una pose que
no ocluya ni ensombrezca el tablero. chess_verification no mueve el
brazo ni lo verifica — asume que ya ocurrió.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Literal

from chess_brain.brain_types import BoardMatrix, VisionInput
from chess_brain.game_state import matrices_equal
from chess_verification.verification_types import (
    PhysicalStateMismatchError,
    SquareMismatch,
    VerificationCaptureError,
    VerificationConfig,
    VerificationResult,
    VerificationStatus,
)
from chess_vision.pipeline import process_frame
from chess_vision.vision_types import VisionError

if TYPE_CHECKING:
    import numpy as np

FrameProvider = Callable[[], "np.ndarray"]


def diff_matrices(expected: BoardMatrix, actual: BoardMatrix) -> list[SquareMismatch]:
    """Compara casilla por casilla (fila 0 = rank 8, col 0 = 'a', misma
    convención que BoardMatrix en chess_brain) y retorna la lista de
    discrepancias. Lista vacía si son idénticas. Función pura, sin
    dependencia de Visión ni de reintentos."""
    mismatches: list[SquareMismatch] = []
    for row in range(8):
        for col in range(8):
            expected_piece = expected[row][col]
            actual_piece = actual[row][col]
            if expected_piece != actual_piece:
                square = f"{chr(ord('a') + col)}{8 - row}"
                mismatches.append(
                    SquareMismatch(
                        square=square, expected=expected_piece, actual=actual_piece
                    )
                )
    return mismatches


def _capture_with_retries(
    frame_provider: FrameProvider,
    piece_model,
    orientation,
    side_to_move: Literal["w", "b"],
    config: VerificationConfig,
) -> tuple[VisionInput, int]:
    """Reintenta la obtención del frame y su lectura vía process_frame
    hasta config.max_capture_retries veces ante cualquier falla de
    *captura*: BoardNotFoundError o LowConfidenceDetectionError (de
    process_frame), o un VisionError de frame_provider() — p. ej.
    fetch_frame fallando por conexión con la ESP32-CAM. Retorna
    (vision_input, intentos_consumidos). Lanza VerificationCaptureError si
    se agotan los reintentos, conservando la última excepción como
    __cause__."""
    last_error: Exception | None = None
    for attempt in range(1, config.max_capture_retries + 1):
        try:
            frame = frame_provider()
            vision_input = process_frame(
                frame=frame,
                piece_model=piece_model,
                orientation=orientation,
                side_to_move=side_to_move,
                confidence_threshold=config.confidence_threshold,
            )
            return vision_input, attempt
        except VisionError as exc:
            last_error = exc
            if attempt < config.max_capture_retries:
                time.sleep(config.retry_backoff_s)
    raise VerificationCaptureError(
        f"No se logró una lectura válida de Visión tras "
        f"{config.max_capture_retries} intento(s)"
    ) from last_error


def verify_move(
    expected_matrix: BoardMatrix,
    frame_provider: FrameProvider,
    piece_model,
    orientation,
    side_to_move: Literal["w", "b"],
    config: VerificationConfig = VerificationConfig(),  # noqa: B008
) -> VerificationResult:
    """Punto de entrada único de chess_verification. Ver M9_SPEC.md §4.2.

    1. Captura y lee Visión, reintentando ante fallas de *captura* hasta
       config.max_capture_retries veces (VerificationCaptureError si se
       agotan).
    2. Compara contra expected_matrix vía chess_brain.matrices_equal. Si
       coincide, retorna MATCH de inmediato.
    3. Si no coincide, recaptura hasta config.max_mismatch_retries veces
       (fallas de *estado*, contador independiente del anterior — ver
       M9_SPEC.md §2.2) antes de declarar la discrepancia final.
    4. Si sigue sin coincidir, lanza PhysicalStateMismatchError con el
       VerificationResult completo (status=MISMATCH, mismatches vía
       diff_matrices). No se intenta ninguna corrección automática.
    """
    total_capture_attempts = 0

    vision_input, attempts = _capture_with_retries(
        frame_provider,
        piece_model,
        orientation,
        side_to_move,
        config,
    )
    total_capture_attempts += attempts

    if matrices_equal(expected_matrix, vision_input.board_matrix):
        return VerificationResult(
            status=VerificationStatus.MATCH,
            mismatches=[],
            capture_attempts=total_capture_attempts,
            mismatch_attempts=0,
            vision_input=vision_input,
        )

    mismatch_attempts = 0
    for mismatch_attempt in range(1, config.max_mismatch_retries + 1):
        mismatch_attempts = mismatch_attempt
        time.sleep(config.retry_backoff_s)
        vision_input, attempts = _capture_with_retries(
            frame_provider,
            piece_model,
            orientation,
            side_to_move,
            config,
        )
        total_capture_attempts += attempts
        if matrices_equal(expected_matrix, vision_input.board_matrix):
            return VerificationResult(
                status=VerificationStatus.MATCH,
                mismatches=[],
                capture_attempts=total_capture_attempts,
                mismatch_attempts=mismatch_attempts,
                vision_input=vision_input,
            )

    result = VerificationResult(
        status=VerificationStatus.MISMATCH,
        mismatches=diff_matrices(expected_matrix, vision_input.board_matrix),
        capture_attempts=total_capture_attempts,
        mismatch_attempts=mismatch_attempts,
        vision_input=vision_input,
    )
    raise PhysicalStateMismatchError(result)
