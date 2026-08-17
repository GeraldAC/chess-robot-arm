"""CLI de diagnóstico standalone de M1 (Captura de imagen).

Análogo a vision_main.py, pero aislado: solo prueba fetch_frame contra
una ESP32-CAM real, sin correr el pipeline de detección/clasificación
completo. Ver M1_SPEC.md §6.1, §9 (protocolo de validación manual).

Uso:
    uv run chess-capture --url http://192.168.1.50/capture --output frame.jpg
"""

from __future__ import annotations

import argparse
import time

import cv2

from chess_capture.camera_capture import fetch_frame
from chess_vision.vision_types import VisionError


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Captura un único frame desde una ESP32-CAM y lo guarda localmente."
    )
    parser.add_argument(
        "--url",
        required=True,
        help="URL completa del endpoint /capture, ej. http://192.168.0.176/capture",
    )
    parser.add_argument(
        "--output",
        default="imgs/capture/frame.jpg",
        help="Ruta donde guardar el frame capturado (default: imgs/capture/frame.jpg)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=5.0,
        help="Timeout en segundos, pasado tal cual a fetch_frame (default: 5.0)",
    )
    return parser


def main() -> int:
    args = build_arg_parser().parse_args()

    print(f"Solicitando frame a {args.url} (timeout={args.timeout}s)...")
    start = time.monotonic()
    try:
        frame = fetch_frame(args.url, timeout=args.timeout)
    except VisionError as exc:
        print(f"[ERROR] fetch_frame falló: {exc}")
        return 1

    elapsed = time.monotonic() - start

    height, width, channels = frame.shape
    print(f"Frame recibido: {width}x{height}, {channels} canales, {elapsed:.2f}s")

    cv2.imwrite(args.output, frame)
    print(f"Guardado en {args.output}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
