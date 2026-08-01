"""Doble de prueba de chess_vision.pipeline (M2/M3). Ver nota en
chess_calibration.py. Usa VisionInput de chess_brain (misma dirección de
dependencia que el sistema real, ver GENERAL_SPEC_M10.md §2)."""

from chess_brain import VisionInput

from .vision_types import Orientation

_PROCESS_FRAME_FAILURE_QUEUE: list[Exception] = []
_FORCE_ORIENTATION_FAILURE = {"exc": None}


def force_next_process_frame_failure(exc: Exception) -> None:
    """Encola un fallo: cada llamada agrega UNA falla consecutiva más,
    no reemplaza la anterior (necesario para simular N reintentos
    fallidos seguidos, ver M10_SPEC.md §7.1)."""
    _PROCESS_FRAME_FAILURE_QUEUE.append(exc)


def force_next_orientation_failure(exc: Exception) -> None:
    _FORCE_ORIENTATION_FAILURE["exc"] = exc


def calibrate_orientation(
    frame, piece_model, corner_detection_kwargs=None
) -> Orientation:
    exc = _FORCE_ORIENTATION_FAILURE["exc"]
    if exc is not None:
        _FORCE_ORIENTATION_FAILURE["exc"] = None
        raise exc
    return Orientation()


def process_frame(
    frame,
    piece_model,
    orientation,
    side_to_move,
    confidence_threshold: float = 0.5,
    corner_detection_kwargs=None,
) -> VisionInput:
    if _PROCESS_FRAME_FAILURE_QUEUE:
        raise _PROCESS_FRAME_FAILURE_QUEUE.pop(0)
    return VisionInput(
        board_matrix=[[None] * 8 for _ in range(8)], side_to_move=side_to_move
    )


def locate_board(frame, corner_detection_kwargs=None, grid_size: int = 8):
    return (None, None)
