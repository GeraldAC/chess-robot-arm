"""chess_orchestrator.inventory — contador en memoria de piezas de repuesto.

M10_SPEC.md §6. No persistente entre sesiones (BOM.md §5: 1 dama de
repuesto por color, gestión manual de reposición).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

Color = Literal["w", "b"]


class SpareQueenUnavailableError(Exception):
    """No queda dama de repuesto física disponible para el color dado."""

    def __init__(self, color: Color):
        self.color = color
        super().__init__(
            f"No queda dama de repuesto disponible para el color '{color}'. "
            "Requiere reposición manual antes de continuar."
        )


@dataclass
class SpareQueenInventory:
    counts: dict[Color, int] = field(default_factory=lambda: {"w": 1, "b": 1})

    def available(self, color: Color) -> int:
        return self.counts.get(color, 0)

    def ensure_available(self, color: Color) -> None:
        if self.available(color) <= 0:
            raise SpareQueenUnavailableError(color)

    def consume(self, color: Color) -> None:
        """Decrementa el contador. Debe llamarse solo tras verificación
        física exitosa de la jugada de promoción (M10_SPEC.md §4.3.i)."""
        self.ensure_available(color)
        self.counts[color] -= 1

    def replenish(self, color: Color, count: int = 1) -> None:
        """Reposición manual, confirmada por el humano (§ human_interface)."""
        self.counts[color] = self.counts.get(color, 0) + count
