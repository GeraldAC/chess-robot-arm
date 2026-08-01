"""Doble de prueba de chess_brain (M4/M5). Ver nota en chess_calibration.py.

Usa python-chess real para el manejo de reglas/FEN (igual que haría la
implementación real, que también envuelve `chess.Board`), pero deja el
"motor" y la "inferencia de Visión" completamente controlables desde los
tests vía flags de módulo.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import chess


class EngineError(Exception):
    pass


class IllegalStateError(Exception):
    pass


@dataclass(frozen=True)
class VisionInput:
    board_matrix: list
    side_to_move: Literal["w", "b"]


@dataclass(frozen=True)
class MoveResult:
    move_uci: str
    from_square: str
    to_square: str
    piece: Literal["P", "N", "B", "R", "Q", "K"]
    is_capture: bool
    captured_piece: Literal["P", "N", "B", "R", "Q", "K"] | None
    is_castle: bool
    castle_side: Literal["kingside", "queenside"] | None
    is_en_passant: bool
    is_promotion: bool
    promotion_piece: Literal["Q", "R", "B", "N"] | None
    resulting_fen: str
    game_status: Literal["ongoing", "check", "checkmate", "stalemate", "draw"]


class SimpleEngine:  # doble mínimo del wrapper de python-chess
    def __init__(self):
        self.quit_called = False

    def quit(self) -> None:
        self.quit_called = True


# ---- Controles de test -----------------------------------------------
_FLAGS = {
    "engine_error": False,
    "illegal_state": False,
    "force_promotion": None,  # None | "Q" | "R" | "N" | "B"
    "force_game_status": None,  # None | "checkmate" | "stalemate" | "draw"
}


def reset_flags() -> None:
    _FLAGS.update(
        engine_error=False,
        illegal_state=False,
        force_promotion=None,
        force_game_status=None,
    )


def force_game_status(status: str | None) -> None:
    _FLAGS["force_game_status"] = status


def force_engine_error(value: bool = True) -> None:
    _FLAGS["engine_error"] = value


def force_illegal_state(value: bool = True) -> None:
    _FLAGS["illegal_state"] = value


def force_promotion(piece: str | None) -> None:
    _FLAGS["force_promotion"] = piece


# ---- API pública documentada ------------------------------------------
def init_engine(stockfish_path: str) -> SimpleEngine:
    return SimpleEngine()


def _pick_move(board: chess.Board) -> chess.Move:
    forced = _FLAGS["force_promotion"]
    if forced:
        for move in board.legal_moves:
            if move.promotion is not None:
                return chess.Move(
                    move.from_square,
                    move.to_square,
                    promotion=chess.Piece.from_symbol(forced.lower()).piece_type,
                )
    return next(iter(board.legal_moves))


def get_best_move(
    board: chess.Board, engine: SimpleEngine, think_time: float = 1.0
) -> chess.Move:
    if _FLAGS["engine_error"]:
        raise EngineError("stockfish no respondió (simulado)")
    return _pick_move(board)


def parse_vision_input(vision_input: VisionInput, board: chess.Board) -> chess.Move:
    if _FLAGS["illegal_state"]:
        raise IllegalStateError(
            "la matriz de Visión no corresponde a ningún movimiento legal"
        )
    move = _pick_move(board)
    board.push(move)
    return move


def build_move_result(
    board: chess.Board, move: chess.Move, board_before: chess.Board
) -> MoveResult:
    piece_obj = board_before.piece_at(move.from_square)
    piece_symbol = piece_obj.symbol().upper() if piece_obj else "P"
    is_capture = board_before.is_capture(move)
    is_en_passant = board_before.is_en_passant(move)
    captured = None
    if is_en_passant:
        captured = "P"
    elif is_capture:
        captured_obj = board_before.piece_at(move.to_square)
        captured = captured_obj.symbol().upper() if captured_obj else None
    is_castle = board_before.is_castling(move)
    castle_side = None
    if is_castle:
        castle_side = (
            "kingside" if board_before.is_kingside_castling(move) else "queenside"
        )
    is_promotion = move.promotion is not None
    promotion_piece = (
        chess.piece_symbol(move.promotion).upper() if move.promotion else None
    )

    if board.is_checkmate():
        status = "checkmate"
    elif board.is_stalemate():
        status = "stalemate"
    elif board.is_insufficient_material():
        status = "draw"
    elif board.is_check():
        status = "check"
    else:
        status = "ongoing"

    if _FLAGS["force_game_status"] is not None:
        status = _FLAGS["force_game_status"]
        _FLAGS["force_game_status"] = None

    return MoveResult(
        move_uci=move.uci(),
        from_square=chess.square_name(move.from_square),
        to_square=chess.square_name(move.to_square),
        piece="P" if is_promotion else piece_symbol,
        is_capture=is_capture,
        captured_piece=captured,
        is_castle=is_castle,
        castle_side=castle_side,
        is_en_passant=is_en_passant,
        is_promotion=is_promotion,
        promotion_piece=promotion_piece,
        resulting_fen=board.fen(),
        game_status=status,
    )


def board_to_matrix(board: chess.Board) -> list:
    return [[None] * 8 for _ in range(8)]


def matrices_equal(a: list, b: list) -> bool:
    return a == b
