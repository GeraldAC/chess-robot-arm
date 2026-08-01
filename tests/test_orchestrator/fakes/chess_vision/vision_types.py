"""Doble de prueba de chess_vision.vision_types. Ver nota en chess_calibration.py."""

from dataclasses import dataclass


class VisionError(Exception):
    pass


class BoardNotFoundError(VisionError):
    pass


class LowConfidenceDetectionError(VisionError):
    def __init__(self, message: str, uncertain_cells=None):
        super().__init__(message)
        self.uncertain_cells = uncertain_cells or []


class OrientationAmbiguousError(VisionError):
    pass


@dataclass(frozen=True)
class Orientation:
    rotation_deg: int = 0
