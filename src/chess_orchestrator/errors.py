"""chess_orchestrator.errors — señales de flujo propias de M10.

No reemplazan las excepciones de M0-M9 (ver ``shims.py``); estas son
las señales que ``chess_orchestrator`` expone hacia quien lo invoque
(CLI u otro caller), luego de aplicar las políticas de M10_SPEC.md §5.
"""

from __future__ import annotations

from typing import Any


class OrchestratorError(Exception):
    """Base de errores de chess_orchestrator."""


class SessionSetupError(OrchestratorError):
    """Fallo no recuperable durante la Fase 0 (setup de sesión).

    Bloquea el arranque — no es un error de partida en curso
    (M10_SPEC.md §4.1, §5).
    """


class GameAbortedError(OrchestratorError):
    """La partida se abortó durante el loop de turno (Fase 1), tras
    agotar las políticas de reintento/corrección manual definidas en
    M10_SPEC.md §5.
    """

    def __init__(self, reason: str, *, detail: Any | None = None):
        self.reason = reason
        self.detail = detail
        super().__init__(reason)
