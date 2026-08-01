"""Doble de prueba de chess_vision.camera_capture (M1). Ver nota en
chess_calibration.py."""

from .vision_types import VisionError

_FORCE_FAILURE = {"value": False}


def force_next_fetch_failure(value: bool = True) -> None:
    _FORCE_FAILURE["value"] = value


def fetch_frame(esp32_cam_url: str, timeout: float = 5.0):
    if _FORCE_FAILURE["value"]:
        _FORCE_FAILURE["value"] = False
        raise VisionError("fallo de red simulado (WiFi ESP32-CAM)")
    return b"fake-jpeg-bytes"
