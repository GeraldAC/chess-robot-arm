"""Fixture: secuencia programable de resultados/errores para simular
chess_vision.pipeline.process_frame en los tests de chess_verification,
sin depender de un modelo YOLO real ni de hardware de cámara — mismo
espíritu que fixtures/fake_yolo.py en test_vision (M2-3)."""

from __future__ import annotations

from collections.abc import Sequence

from chess_brain.brain_types import VisionInput


class FakeVisionSequence:
    """Cada llamada consume el siguiente elemento de `outcomes`. Un
    elemento puede ser un VisionInput (éxito) o una excepción ya
    instanciada (se relanza tal cual)."""

    def __init__(self, outcomes: Sequence[VisionInput | Exception]):
        self._outcomes = list(outcomes)
        self._calls = 0

    def __call__(self, *args, **kwargs) -> VisionInput:
        if self._calls >= len(self._outcomes):
            raise AssertionError(
                "FakeVisionSequence: más llamadas de las esperadas "
                f"({self._calls + 1} > {len(self._outcomes)})"
            )
        outcome = self._outcomes[self._calls]
        self._calls += 1
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    @property
    def call_count(self) -> int:
        return self._calls
