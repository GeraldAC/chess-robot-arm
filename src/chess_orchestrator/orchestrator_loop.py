"""Ciclo de partida de chess_orchestrator (M10). Ver M10_SPEC.md §7, §8, §9.

`run_game` es la única función pública pensada para uso externo directo
(orchestrator_main la invoca); el resto son pasos de turno reutilizados
también por orchestrator_recovery al aplicar la acción "reverificar".
"""

from __future__ import annotations

from collections.abc import Callable

from chess_actuators import TrajectoryExecutionError, execute_trajectory
from chess_brain import (
    EngineError,
    IllegalStateError,
    board_to_matrix,
    build_move_result,
    get_best_move,
    parse_vision_input,
)
from chess_kinematics import plan_trajectory
from chess_planner import UnsupportedPromotionError, plan_move
from chess_verification import (
    PhysicalStateMismatchError,
    VerificationCaptureError,
    verify_move,
)
from chess_vision.vision_types import VisionError

from . import orchestrator_session as sess
from .orchestrator_types import (
    TERMINAL_GAME_RESULTS,
    OrchestratorStatus,
    PauseContext,
    PauseReason,
    RecoveryAction,
    SessionContext,
)


def _game_over_or(
    ctx: SessionContext, next_status: OrchestratorStatus
) -> OrchestratorStatus:
    if (
        ctx.last_move_result is not None
        and ctx.last_move_result.game_status in TERMINAL_GAME_RESULTS
    ):
        return OrchestratorStatus.GAME_OVER
    return next_status


def play_turn_human(ctx: SessionContext) -> OrchestratorStatus:
    """M10_SPEC.md §7."""
    ctx.status = OrchestratorStatus.READING_HUMAN_MOVE
    human_color = sess.color_str(ctx.board.turn)

    try:
        vision_input = sess.capture_with_retry(ctx, side_to_move=human_color)
    except VisionError as exc:
        ctx.pause = PauseContext.create(
            PauseReason.HUMAN_CAPTURE_FAILURE,
            message=(
                "No se pudo leer el tablero tras agotar los reintentos de "
                f"captura ({ctx.config.human_capture_config.max_capture_retries}). "
                f"Último error: {exc}"
            ),
        )
        return OrchestratorStatus.PAUSED_INTERVENTION

    board_before = ctx.board.copy()
    try:
        move = parse_vision_input(vision_input, ctx.board)
    except IllegalStateError as exc:
        ctx.pause = PauseContext.create(
            PauseReason.ILLEGAL_HUMAN_STATE,
            message=(
                "Visión reportó una posición que no corresponde a ningún "
                f"movimiento humano legal: {exc}"
            ),
            diagnostic=vision_input,
        )
        return OrchestratorStatus.PAUSED_INTERVENTION

    ctx.last_move_result = build_move_result(ctx.board, move, board_before)
    return _game_over_or(ctx, OrchestratorStatus.ENGINE_THINKING)


def _advance_after_execution(ctx: SessionContext) -> OrchestratorStatus:
    """Pose HOME + verificación (M10_SPEC.md §8, pasos 8-10). Se reutiliza
    tal cual como acción de recuperación "reverificar" (§9): lo que
    importa es el estado final del tablero, no si `execute_trajectory`
    había reportado éxito interno la primera vez."""
    ctx.status = OrchestratorStatus.VERIFYING_ROBOT_MOVE
    try:
        sess.move_to_home(ctx)
        expected_matrix = board_to_matrix(ctx.board)
        verify_move(
            expected_matrix,
            sess.make_frame_provider(ctx.config),
            ctx.config.piece_model_path,
            ctx.orientation,
            side_to_move=sess.color_str(ctx.board.turn),
            config=ctx.config.verification_config,
        )  # no lanza -> MATCH implícito (contrato de verify_move, M9_SPEC_M10.md)
    except VerificationCaptureError as exc:
        ctx.pause = PauseContext.create(
            PauseReason.VERIFICATION_CAPTURE_FAILURE,
            message=f"No se pudo capturar/leer el tablero para verificar la jugada del motor: {exc}",
        )
        return OrchestratorStatus.PAUSED_INTERVENTION
    except PhysicalStateMismatchError as exc:
        ctx.pause = PauseContext.create(
            PauseReason.PHYSICAL_MISMATCH,
            message=(
                "El estado físico del tablero no coincide con el esperado "
                "tras la jugada del motor."
            ),
            diagnostic=exc.result,
        )
        return OrchestratorStatus.PAUSED_INTERVENTION

    ctx.pause = None
    return _game_over_or(ctx, OrchestratorStatus.WAITING_HUMAN_MOVE)


def play_turn_engine(ctx: SessionContext) -> OrchestratorStatus:
    """M10_SPEC.md §8."""
    ctx.status = OrchestratorStatus.ENGINE_THINKING
    board_before = ctx.board.copy()
    try:
        move = get_best_move(ctx.board, ctx.engine, ctx.config.think_time_s)
    except EngineError as exc:
        ctx.pause = PauseContext.create(
            PauseReason.ENGINE_FAILURE, message=f"El motor no respondió: {exc}"
        )
        return OrchestratorStatus.PAUSED_INTERVENTION

    ctx.board.push(
        move
    )  # M10 aplica la jugada; get_best_move no muta (M4_M5_SPEC_M10.md §3)
    ctx.last_move_result = build_move_result(ctx.board, move, board_before)

    ctx.status = OrchestratorStatus.PLANNING_ROBOT_MOVE
    try:
        physical_plan = plan_move(ctx.last_move_result, board_before)
    except UnsupportedPromotionError as exc:
        ctx.pause = PauseContext.create(
            PauseReason.UNSUPPORTED_PROMOTION,
            message=(
                "El motor eligió una subpromoción sin pieza física de "
                f"repuesto en v1: {exc}"
            ),
        )
        return OrchestratorStatus.PAUSED_INTERVENTION

    trajectory = plan_trajectory(physical_plan, ctx.joint_map)

    ctx.status = OrchestratorStatus.EXECUTING_ROBOT_MOVE
    try:
        execute_trajectory(
            trajectory, ctx.driver, ctx.actuator_calibration, ctx.config.actuator_config
        )
    except TrajectoryExecutionError as exc:
        ctx.pause = PauseContext.create(
            PauseReason.TRAJECTORY_FAILURE,
            message=(
                "Fallo al ejecutar la trayectoria del brazo; el brazo queda "
                f"congelado en la última posición confirmada: {exc}"
            ),
            diagnostic=exc.partial_report,
        )
        return OrchestratorStatus.PAUSED_INTERVENTION

    return _advance_after_execution(ctx)


def run_game(
    ctx: SessionContext,
    resolve_pause: Callable[[PauseContext], RecoveryAction],
) -> OrchestratorStatus:
    """Super-loop (M10_SPEC.md §4.2, diagrama de estados). Despacha solo
    sobre los estados de "llegada" (WAITING_HUMAN_MOVE, ENGINE_THINKING,
    PAUSED_INTERVENTION); los demás son sub-estados transitorios fijados
    dentro de las funciones de turno para observabilidad."""
    from . import orchestrator_recovery as recovery

    while ctx.status not in (OrchestratorStatus.GAME_OVER, OrchestratorStatus.ABORTED):
        if ctx.status == OrchestratorStatus.WAITING_HUMAN_MOVE:
            ctx.status = play_turn_human(ctx)
        elif ctx.status == OrchestratorStatus.ENGINE_THINKING:
            ctx.status = play_turn_engine(ctx)
        elif ctx.status == OrchestratorStatus.PAUSED_INTERVENTION:
            assert ctx.pause is not None
            action = resolve_pause(ctx.pause)
            ctx.status = recovery.apply_recovery_action(ctx, action)
        else:  # pragma: no cover - defensivo, no debería alcanzarse
            raise AssertionError(f"Estado inesperado en el super-loop: {ctx.status}")

    return ctx.status
