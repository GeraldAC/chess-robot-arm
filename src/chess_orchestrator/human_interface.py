"""chess_orchestrator.human_interface — punto de interacción humana.

Resuelve, con la implementación más simple posible, el pendiente #1 de
M10_SPEC.md §10 ("mecanismo de UX para 'el humano ya movió'") y las
pausas de intervención manual de §5/§6. El protocolo (``HumanInterface``)
es intencionalmente mínimo para poder swapear la implementación de
consola por un botón físico, un sensor o una GUI sin tocar
``session.py``/``game_loop.py``.
"""

from __future__ import annotations

from typing import Protocol


class HumanInterface(Protocol):
    def notify(self, message: str) -> None:
        """Mensaje informativo, no bloqueante."""

    def wait_for_human_move(self) -> None:
        """Bloquea hasta que el humano señala que completó su jugada física."""

    def wait_for_confirmation(self, message: str) -> None:
        """Bloquea mostrando ``message`` hasta que el humano confirma."""

    def wait_for_replenishment(self, color: str) -> None:
        """Bloquea hasta que el humano confirma haber repuesto la dama
        de repuesto física del color dado."""


class ConsoleHumanInterface:
    """Implementación v1: bloquea en ``input()``.

    Suficiente para el prototipo de laboratorio (un único operador
    frente a la laptop); no apto para operación desatendida. Reemplazar
    por una implementación basada en botón/sensor/GUI es un cambio
    aislado a este archivo.
    """

    def notify(self, message: str) -> None:
        print(f"[chess_orchestrator] {message}")

    def wait_for_human_move(self) -> None:
        input(
            "[chess_orchestrator] Presioná ENTER cuando hayas completado tu jugada física... "
        )

    def wait_for_confirmation(self, message: str) -> None:
        input(f"[chess_orchestrator] {message} Presioná ENTER para continuar... ")

    def wait_for_replenishment(self, color: str) -> None:
        input(
            f"[chess_orchestrator] No queda dama de repuesto para '{color}'. "
            "Reponé la pieza física y presioná ENTER... "
        )
