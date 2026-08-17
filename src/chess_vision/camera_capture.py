"""Bridge de captura HTTP para M1 dentro de chess_vision.

Mantiene compatibilidad con el contrato de integración esperado por la suite
(
    patch("chess_vision.camera_capture.requests.get")
    y `from chess_vision.camera_capture import fetch_frame`
), reutilizando la misma lógica que en chess_capture.camera_capture.
"""

from __future__ import annotations

import cv2
import numpy as np
import requests

from chess_vision.vision_types import RawFrame, VisionError


def fetch_frame(esp32_cam_url: str, timeout: float = 5.0) -> RawFrame:
    """Descarga un frame JPEG desde el endpoint HTTP de la ESP32-CAM."""
    try:
        response = requests.get(esp32_cam_url, timeout=timeout)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise VisionError(
            f"No se pudo obtener el frame de {esp32_cam_url}: {exc}"
        ) from exc

    image_array = np.frombuffer(response.content, dtype=np.uint8)
    frame = cv2.imdecode(image_array, cv2.IMREAD_COLOR)

    if frame is None:
        raise VisionError(
            f"No se pudo decodificar la imagen recibida de {esp32_cam_url}"
        )

    return frame


__all__ = ["fetch_frame", "VisionError"]
