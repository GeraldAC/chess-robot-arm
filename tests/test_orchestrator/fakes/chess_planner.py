"""Doble de prueba de chess_planner (M6). Ver nota en chess_calibration.py."""

from dataclasses import dataclass
from enum import Enum
from typing import Literal


class Zone(str, Enum):
    DISCARD_WHITE = "DISCARD_WHITE"
    DISCARD_BLACK = "DISCARD_BLACK"
    SPARE_WHITE = "SPARE_WHITE"
    SPARE_BLACK = "SPARE_BLACK"


class UnsupportedPromotionError(Exception):
    pass


@dataclass(frozen=True)
class PieceTransfer:
    origin: str
    destination: str
    piece: str
    color: Literal["w", "b"]


PhysicalPlan = list  # list[PieceTransfer]


def plan_move(move_result, board_before) -> PhysicalPlan:
    if move_result.is_promotion and move_result.promotion_piece != "Q":
        raise UnsupportedPromotionError(
            f"Subpromoción no soportada: {move_result.promotion_piece}"
        )
    color: Literal["w", "b"] = "w" if board_before.turn else "b"
    transfers = [
        PieceTransfer(
            origin=move_result.from_square,
            destination=move_result.to_square,
            piece=move_result.piece,
            color=color,
        )
    ]
    if move_result.is_capture:
        discard = Zone.DISCARD_WHITE.value if color == "b" else Zone.DISCARD_BLACK.value
        transfers.insert(
            0,
            PieceTransfer(
                origin=move_result.to_square,
                destination=discard,
                piece=move_result.captured_piece or "P",
                color="b" if color == "w" else "w",
            ),
        )
    return transfers
