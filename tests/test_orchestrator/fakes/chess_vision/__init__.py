"""Doble de prueba de chess_vision (M1/M2/M3). Ver nota en chess_calibration.py."""

from .pipeline import calibrate_orientation, locate_board, process_frame
from .vision_types import (
    BoardNotFoundError,
    LowConfidenceDetectionError,
    OrientationAmbiguousError,
    VisionError,
)

__all__ = [
    "BoardNotFoundError",
    "LowConfidenceDetectionError",
    "OrientationAmbiguousError",
    "VisionError",
    "calibrate_orientation",
    "locate_board",
    "process_frame",
]
