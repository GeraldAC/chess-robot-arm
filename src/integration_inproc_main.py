"""Main integrador (en proceso) que ejecuta Vision (M2+M3) y pasa el VisionInput
directamente al Brain (M4+M5) en memoria.

Flujo:
  1) Cargar imagen y modelo de piezas
  2) Ejecutar pipeline.process_frame -> VisionInput
  3) Aplicar VisionInput sobre un chess.Board local (parse_vision_input)
  4) Pedir a Stockfish la mejor respuesta y mostrar MoveResult

Uso recomendado (desde la raíz del repo):
  python ./src/integration_inproc_main.py --image imgs/vision/frame-00.jpeg"

Nota: requiere las mismas dependencias que los mains individuales (ultralytics, stockfish binario, etc.).
"""

from __future__ import annotations

import argparse
import random
import sys
from pathlib import Path

import chess
import cv2
import matplotlib.pyplot as plt

from chess_brain.brain_types import VisionInput
from chess_brain.decision_engine import EngineError, get_best_move, init_engine
from chess_brain.display import render_board, render_move_result
from chess_brain.game_state import IllegalStateError
from chess_brain.io_adapter import build_move_result, parse_vision_input
from chess_vision.pipeline import calibrate_orientation, process_frame
from chess_vision.vision_main import _load_model
from chess_vision.vision_types import (
    BoardNotFoundError,
    LowConfidenceDetectionError,
    VisionError,
)


def _parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Integra Vision -> Brain en proceso (ejecuta pipeline y aplica la salida al motor).",
    )
    p.add_argument(
        "--image",
        default="./imgs/vision/frame-00.jpeg",
        help="Ruta a la imagen local.",
    )
    p.add_argument(
        "--model",
        default="./src/chess_vision/models/chess-model-yolov8m.pt",
        help="Ruta al modelo de piezas (.pt).",
    )
    p.add_argument("--side-to-move", choices=["w", "b"], default="w")
    p.add_argument(
        "--orientation", choices=["identity", "rotated_180"], default="identity"
    )
    p.add_argument(
        "--calibrate",
        action="store_true",
        help="Resolver orientación automáticamente antes de procesar.",
    )
    p.add_argument("--confidence-threshold", type=float, default=0.25)

    # Brain / engine args
    p.add_argument(
        "--stockfish-path",
        default="./src/chess_brain/engine_binaries/stockfish.exe",
        help="Ruta al binario de Stockfish.",
    )
    p.add_argument(
        "--think-time",
        type=float,
        default=1.0,
        help="Segundos que Stockfish piensa por jugada.",
    )
    p.add_argument(
        "--infer-human-move",
        action="store_true",
        help="Inferir y aplicar el movimiento humano comparando contra la posición previa (COMPORTAMIENTO LEGACY). Por defecto se interpreta la matriz de Vision como la posición actual.",
    )
    p.add_argument(
        "--output-uci",
        action="store_true",
        help="Imprimir SOLO la jugada UCI del motor como salida (útil para llamadas desde scripts).",
    )
    return p.parse_args(argv)


# Motor decide la respuesta
def _choose_heuristic_move(b: chess.Board) -> chess.Move:
    """Heurística rápida como fallback cuando Stockfish no está disponible.

    - Prefiere capturas de mayor valor.
    - Luego movimientos que ponen jaque.
    - Luego movimientos que llevan a casillas centrales.
    - Finalmente elige aleatoriamente entre los mejores candidatos.
    """
    values = {
        chess.PAWN: 1,
        chess.KNIGHT: 3,
        chess.BISHOP: 3,
        chess.ROOK: 5,
        chess.QUEEN: 9,
        chess.KING: 0,
    }
    legal = list(b.legal_moves)
    if not legal:
        raise ValueError("No hay movimientos legales en la posición dada.")

    captures = []
    for mv in legal:
        # determinar pieza capturada (incluye en-passant)
        captured = b.piece_at(mv.to_square)
        if captured is None and b.is_en_passant(mv):
            # captura al paso: la pieza capturada está detrás del to_square
            ep_sq = mv.to_square + (8 if b.turn == chess.WHITE else -8)
            captured = b.piece_at(ep_sq)
        if captured is not None:
            score = values.get(captured.piece_type, 0)
            # valorar si tras la captura se da jaque
            trial = b.copy()
            trial.push(mv)
            if trial.is_check():
                score += 0.5
            captures.append((score, mv))
    if captures:
        captures.sort(key=lambda x: (-x[0]))
        return captures[0][1]

    # buscar moves que dan jaque
    checks = []
    for mv in legal:
        trial = b.copy()
        trial.push(mv)
        if trial.is_check():
            checks.append(mv)
    if checks:

        return random.choice(checks)

    # valorar control del centro y desarrollo
    central = {chess.D4, chess.E4, chess.D5, chess.E5}
    best_score = None
    best_moves = []
    for mv in legal:
        score = 0
        if mv.to_square in central:
            score += 3
        # favorecer avances de peón hacia el centro
        if (
            b.piece_at(mv.from_square)
            and b.piece_at(mv.from_square).piece_type == chess.PAWN
        ):
            file_from = chess.square_file(mv.from_square)
            file_to = chess.square_file(mv.to_square)
            # avance vertical
            if file_from == file_to:
                score += 1
        # favorecer desarrollo de caballos/alfiles
        pt = (
            b.piece_at(mv.from_square).piece_type
            if b.piece_at(mv.from_square)
            else None
        )
        if pt in (chess.KNIGHT, chess.BISHOP):
            score += 1
        if best_score is None or score > best_score:
            best_score = score
            best_moves = [mv]
        elif score == best_score:
            best_moves.append(mv)

    return random.choice(best_moves)


def _matrix_to_board(matrix, side_to_move: str) -> chess.Board:
    b = chess.Board()
    b.clear()
    # matrix[0] = rank 8, matrix[7] = rank 1
    _type_map = {
        "P": chess.PAWN,
        "N": chess.KNIGHT,
        "B": chess.BISHOP,
        "R": chess.ROOK,
        "Q": chess.QUEEN,
        "K": chess.KING,
    }
    for r, row in enumerate(matrix):
        rank = 7 - r  # matrix row 0 -> rank 7 (rank 8)
        for f, cell in enumerate(row):
            if not cell:
                continue
            color = chess.WHITE if cell[0] == "w" else chess.BLACK
            piece_char = cell[1]
            piece_type = _type_map.get(piece_char)
            if piece_type is None:
                raise ValueError(f"Código de pieza desconocido: {cell}")
            sq = chess.square(f, rank)
            b.set_piece_at(sq, chess.Piece(piece_type, color))
    b.turn = chess.WHITE if side_to_move == "w" else chess.BLACK
    # Note: castling rights, ep targets and move counters are unknown from Vision;
    # they are left as defaults (no castling rights). This may affect engine decisions
    # in edge cases. If needed, heuristics may be added.
    return b


def run() -> int:
    args = _parse_args(sys.argv[1:])

    image_path = Path(args.image)
    if not image_path.exists():
        print(f"ERROR: no se encontró la imagen '{image_path}'.")
        return 1

    frame = cv2.imread(str(image_path))
    if frame is None:
        print(f"ERROR: '{image_path}' existe pero no se pudo decodificar como imagen.")
        return 1

    # Cargar modelo de piezas (usa el loader presente en vision_main para comportamiento idéntico)
    try:
        piece_model = _load_model(args.model)
    except SystemExit:
        # _load_model llama sys.exit en errores; pasar ese código hacia fuera
        return 1

    # Calibrar / resolver orientación si se pidió
    try:
        if args.calibrate:
            orientation = calibrate_orientation(frame, piece_model)
            print(f"Orientación resuelta automáticamente: {orientation}")
        else:
            orientation = args.orientation
            print(f"Orientación usada: {orientation}")

        # Ejecutar pipeline para obtener VisionInput
        vision_input: VisionInput = process_frame(
            frame,
            piece_model,
            orientation=orientation,
            side_to_move=args.side_to_move,
            confidence_threshold=args.confidence_threshold,
        )

    except BoardNotFoundError as exc:
        print(f"ERROR (BoardNotFoundError): {exc}")
        return 1
    except LowConfidenceDetectionError as exc:
        print(f"ERROR (LowConfidenceDetectionError): {exc}")
        return 1
    except VisionError as exc:
        print(f"ERROR (VisionError): {exc}")
        return 1

    print("\nVisionInput obtenido:")
    print(f"  side_to_move = {vision_input.side_to_move!r}")
    print("  board_matrix = [")
    for row in vision_input.board_matrix:
        print(f"    {row!r},")
    print("  ]\n")

    # Inicializar motor y aplicar la jugada reportada por Vision
    try:
        engine = init_engine(args.stockfish_path)
    except EngineError as exc:
        print(f"Error al iniciar Stockfish: {exc}")
        return 1

    # Preparar tablero según el modo solicitado.
    # Por defecto se interpreta vision_input.board_matrix como la POSICIÓN ACTUAL
    # y se pide la mejor respuesta del motor para side_to_move reportado.
    # Si --infer-human-move se activa, intentamos inferir y aplicar un movimiento
    # humano comparando contra una Board inicial (comportamiento legacy).
    try:
        if args.infer_human_move:
            board = chess.Board()
            # Intentar inferir y aplicar el movimiento humano (legacy)
            try:
                applied_move = parse_vision_input(vision_input, board)
            except IllegalStateError as exc:
                print(
                    f"ERROR al parsear VisionInput (inferir movimiento humano): {exc}"
                )
                return 1

            board_before = board.copy()
            result = build_move_result(board, applied_move, board_before)

            print("Posición tras aplicar el movimiento humano (vision -> inferido):")
            print(render_board(board))
            print(render_move_result(result, "Humano"))
        else:
            # Tratar la matriz de Vision como la posición actual y construir el board
            board = _matrix_to_board(
                vision_input.board_matrix, vision_input.side_to_move
            )
            print("Posición actual tomada desde Vision:")
            print(render_board(board))

        try:
            robot_move = get_best_move(board, engine, think_time=args.think_time)
        except Exception:
            # Si Stockfish falla por cualquier motivo (engine muerto, excepciones), usar heurística local
            try:
                robot_move = _choose_heuristic_move(board)
            except Exception as e:
                print(f"ERROR al escoger jugada por heurística: {e}")
                return 1

        # Si se quiere SOLO la jugada UCI, imprimir y salir
        if args.output_uci:
            print(robot_move.uci())
            return 0

        board_before_robot = board.copy()
        board.push(robot_move)
        robot_result = build_move_result(board, robot_move, board_before_robot)

        print("\nRespuesta (movimiento del motor):")
        print(render_board(board))
        print(render_move_result(robot_result, "Robot"))
        plt.show()

    finally:
        # Asegurar cerrar el motor si fue abierto
        try:
            engine.quit()
        except Exception:
            return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(run())
