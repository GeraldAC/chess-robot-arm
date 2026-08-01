"""Manejo unificado de pausa/intervención humana (M10_SPEC.md §9).

Principio (§9.1): ningún error de partida se resuelve solo. Toda
transición a PAUSED_INTERVENTION expone un PauseContext; el Orquestador
nunca decide por sí mismo qué acción tomar — eso lo hace `resolve_pause`
(inyectado, ver orchestrator_loop.run_game), y aquí solo se traduce la
acción elegida a la siguiente transición de estado (tabla de §9.2).
"""

from __future__ import annotations

from . import orchestrator_loop as loop
from .orchestrator_types import (
    OrchestratorStatus,
    PauseContext,
    RecoveryAction,
    SessionContext,
)


def console_resolve_pause(pause: PauseContext) -> RecoveryAction:
    """Interfaz de operador v1 (M10_SPEC.md §9.3): prompt de consola
    bloqueante. Una UI gráfica queda fuera de alcance (§13)."""
    print(f"\n[PAUSA] {pause.reason.value}: {pause.message}")
    if pause.diagnostic is not None:
        print(f"  Diagnóstico: {pause.diagnostic!r}")

    options = pause.available_actions
    prompt = " / ".join(options)
    while True:
        choice = input(f"Acción ({prompt}): ").strip()
        if choice in options:
            return choice  # type: ignore[return-value]
        print(f"Acción inválida. Elegí una de: {prompt}")


def apply_recovery_action(
    ctx: SessionContext, action: RecoveryAction
) -> OrchestratorStatus:
    """Traduce la acción elegida por el operador a la siguiente transición
    de estado. Ver tabla M10_SPEC.md §9.2."""
    if action not in ctx.pause.available_actions:
        raise ValueError(
            f"Acción '{action}' no disponible para el motivo de pausa "
            f"{ctx.pause.reason.value}. Disponibles: {ctx.pause.available_actions}"
        )

    if action == "abortar":
        return OrchestratorStatus.ABORTED

    if action == "reintentar_motor":
        # EngineError ocurre antes de mutar ctx.board (get_best_move no
        # aplica la jugada) -> reintentar desde cero es seguro.
        ctx.pause = None
        return OrchestratorStatus.ENGINE_THINKING

    if action == "reintentar_lectura":
        # HUMAN_CAPTURE_FAILURE / ILLEGAL_HUMAN_STATE: ambos ocurren antes
        # de que parse_vision_input aplique una jugada válida -> reintentar
        # desde cero es seguro.
        ctx.pause = None
        return OrchestratorStatus.WAITING_HUMAN_MOVE

    if action == "reverificar":
        # TRAJECTORY_FAILURE / PHYSICAL_MISMATCH / VERIFICATION_CAPTURE_FAILURE:
        # mismo mecanismo unificado (M10_SPEC.md §2.2) — el operador ya
        # corrigió el tablero/brazo a mano; se repite pose HOME + verify_move
        # contra el mismo estado esperado (ctx.last_move_result no cambia).
        ctx.pause = None
        return loop._advance_after_execution(ctx)

    raise AssertionError(
        f"Acción de recuperación no manejada: {action}"
    )  # pragma: no cover
