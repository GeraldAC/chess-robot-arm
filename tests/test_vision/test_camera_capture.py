"""Tests de chess_vision.camera_capture.fetch_frame (M1).

Validado contra el código fuente real de camera_capture.py (usa
requests.get(url, timeout=timeout) + response.raise_for_status()).
Ver M1_SPEC.md §12.1 para la tabla de casos.
"""

from __future__ import annotations

from unittest.mock import Mock, patch

import cv2
import numpy as np
import pytest
import requests

from chess_capture.camera_capture import fetch_frame
from chess_vision.vision_types import VisionError

FAKE_URL = "http://192.168.1.50/capture"


def _fake_jpeg_bytes() -> bytes:
    """Genera bytes de un JPEG válido pequeño, real (no un mock), para
    que cv2.imdecode pueda decodificarlo de verdad."""
    image = np.zeros((10, 10, 3), dtype=np.uint8)
    ok, encoded = cv2.imencode(".jpg", image)
    assert ok
    return encoded.tobytes()


@patch("chess_vision.camera_capture.requests.get")
def test_fetch_frame_success_returns_decoded_array(mock_get: Mock) -> None:
    mock_response = Mock(status_code=200, content=_fake_jpeg_bytes())
    mock_get.return_value = mock_response

    frame = fetch_frame(FAKE_URL, timeout=5.0)

    assert frame.shape == (10, 10, 3)
    mock_get.assert_called_once_with(FAKE_URL, timeout=5.0)


@patch("chess_vision.camera_capture.requests.get")
def test_fetch_frame_non_200_status_raises_vision_error(mock_get: Mock) -> None:
    # Caso 503 documentado en M1_SPEC.md §4 ("fallo de captura").
    # fetch_frame usa response.raise_for_status(), no revisa
    # status_code manualmente — hay que mockear ese método explícito.
    mock_response = Mock(status_code=503, content=b"capture failed")
    mock_response.raise_for_status.side_effect = requests.exceptions.HTTPError(
        "503 Server Error"
    )
    mock_get.return_value = mock_response

    with pytest.raises(VisionError):
        fetch_frame(FAKE_URL)


@patch("chess_vision.camera_capture.requests.get")
def test_fetch_frame_undecodable_body_raises_vision_error(mock_get: Mock) -> None:
    mock_response = Mock(status_code=200, content=b"esto no es un jpeg")
    mock_get.return_value = mock_response

    with pytest.raises(VisionError):
        fetch_frame(FAKE_URL)


@patch("chess_vision.camera_capture.requests.get")
def test_fetch_frame_timeout_raises_vision_error(mock_get: Mock) -> None:
    mock_get.side_effect = requests.exceptions.Timeout()

    with pytest.raises(VisionError):
        fetch_frame(FAKE_URL, timeout=2.0)

    mock_get.assert_called_once_with(FAKE_URL, timeout=2.0)


@patch("chess_vision.camera_capture.requests.get")
def test_fetch_frame_connection_error_raises_vision_error(mock_get: Mock) -> None:
    mock_get.side_effect = requests.exceptions.ConnectionError()

    with pytest.raises(VisionError):
        fetch_frame(FAKE_URL)
