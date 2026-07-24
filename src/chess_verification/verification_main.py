"""CLI de producto de chess_verification (M9): ejecuta la comparación
de verificación sobre una imagen local, sin depender de la ESP32-CAM
real ni del brazo físico. Ver M9_SPEC.md §4.3.

Con --image fijo no hay recaptura real posible: cada "reintento" vuelve
a leer el mismo archivo del disco. Suficiente para probar la lógica de
comparación y conteo de intentos, no la robustez ante variación real de
iluminación entre capturas (ver M9_SPEC.md §4.3, §7).
"""

from __future__ import annotations

import argparse
import sys

import chess

from chess_brain.game_state import board_to_matrix
from chess_verification.verification_core import verify_move
from chess_verification.verification_types import (
    PhysicalStateMismatchError,
    VerificationCaptureError,
    VerificationConfig,
)
from chess_vision.vision_types import BoardNotFoundError


def _load_piece_model(model_path: str):
    """Import diferido de ultralytics: solo se necesita si de verdad se
    ejecuta el CLI contra un modelo real, no para importar este módulo
    (ni para los tests, que mockean esta función)."""
    from ultralytics import YOLO

    return YOLO(model_path)


def _make_frame_provider(image_path: str):
    """Retorna un frame_provider que relee `image_path` en cada llamada.
    Import diferido de cv2 por el mismo motivo que _load_piece_model."""

    def _provider():
        import cv2

        frame = cv2.imread(image_path)
        if frame is None:
            raise BoardNotFoundError(f"No se pudo leer la imagen: {image_path}")
        return frame

    return _provider


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Verificación post-movimiento (M9) sobre una imagen local, "
            "sin depender de la ESP32-CAM ni del brazo físico."
        )
    )
    parser.add_argument(
        "--image", required=True, help="Ruta a la imagen local del tablero"
    )
    parser.add_argument(
        "--model",
        required=True,
        help="Ruta al modelo de piezas (chess-model-yolov8m.pt)",
    )
    parser.add_argument(
        "--expected-fen",
        required=True,
        dest="expected_fen",
        help="FEN del estado esperado tras la jugada del robot",
    )
    parser.add_argument(
        "--orientation",
        default="identity",
        choices=["identity", "rotated_180"],
        help="Orientación fija a usar (misma convención que vision_main.py, M2-3)",
    )
    parser.add_argument(
        "--side-to-move",
        default="w",
        choices=["w", "b"],
        dest="side_to_move",
    )
    parser.add_argument(
        "--max-capture-retries",
        type=int,
        default=3,
        dest="max_capture_retries",
    )
    parser.add_argument(
        "--max-mismatch-retries",
        type=int,
        default=1,
        dest="max_mismatch_retries",
    )
    parser.add_argument(
        "--confidence-threshold",
        type=float,
        default=0.5,
        dest="confidence_threshold",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_arg_parser()
    args = parser.parse_args(argv)

    try:
        expected_board = chess.Board(args.expected_fen)
    except ValueError as exc:
        print(f"FEN inválido: {exc}")
        return 1

    expected_matrix = board_to_matrix(expected_board)
    piece_model = _load_piece_model(args.model)
    frame_provider = _make_frame_provider(args.image)
    config = VerificationConfig(
        max_capture_retries=args.max_capture_retries,
        max_mismatch_retries=args.max_mismatch_retries,
        confidence_threshold=args.confidence_threshold,
    )

    try:
        result = verify_move(
            expected_matrix=expected_matrix,
            frame_provider=frame_provider,
            piece_model=piece_model,
            orientation=args.orientation,
            side_to_move=args.side_to_move,
            config=config,
        )
    except VerificationCaptureError as exc:
        print(f"Fallo de captura de Visión: {exc}")
        return 1
    except PhysicalStateMismatchError as exc:
        print(
            f"MISMATCH tras {exc.result.mismatch_attempts} recaptura(s) "
            f"({exc.result.capture_attempts} captura(s) de Visión en total):"
        )
        for mismatch in exc.result.mismatches:
            print(
                f"  {mismatch.square}: esperado={mismatch.expected!r} actual={mismatch.actual!r}"
            )
        return 1

    print(
        f"MATCH (capture_attempts={result.capture_attempts}, "
        f"mismatch_attempts={result.mismatch_attempts})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
