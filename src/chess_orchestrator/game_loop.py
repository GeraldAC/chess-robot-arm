"""chess_orchestrator.game_loop — Fase 1: loop de partida.

Ver M10_SPEC.md §4.2 (turno humano), §4.3 (turno motor) y §5 (tabla de
manejo de errores).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import chess

from .config import M10Config
from .errors import GameAbortedError
from .human_interface import HumanInterface
from .inventory import SpareQueenUnavailableError
from .ports import OrchestratorPorts
from .session import SessionContext, move_to_home, setup_session, teardown_session
from .shims import (
    EngineError,
    IllegalStateError,
    PhysicalStateMismatchError,
    TrajectoryExecutionError,
    UnsupportedPromotionError,
    VerificationCaptureError,
    VisionError,
)

TERMINAL_STATUSES = {"checkmate", "stalemate", "draw"}


@dataclass
class GameResult:
    final_status: str
    final_fen: str
    move_log: list = field(default_factory=list)


def _is_terminal(game_status: str) -> bool:
    return game_status in TERMINAL_STATUSES


def _is_robot_turn(board: chess.Board, robot_color: str) -> bool:
    return (board.turn == chess.WHITE) == (robot_color == "w")


def _capture_vision_input(ctx: SessionContext, side_to_move: str):
    """Captura + procesa un frame, con reintentos ante ``VisionError``
    (base, cubre también los subtipos por herencia — mitigación de
    M10_SPEC.md §0 ante el gap de M1/M9)."""
    last_exc: Exception | None = None
    for attempt in range(1, ctx.config.max_human_capture_retries + 1):
        try:
            frame = ctx.ports.fetch_frame(ctx.config.esp32_cam_url, 5.0)
            return ctx.ports.process_frame(
                frame,
                ctx.ports.piece_model,
                ctx.orientation,
                side_to_move,
                confidence_threshold=ctx.config.vision_confidence_threshold,
            )
        except VisionError as exc:
            last_exc = exc
            ctx.human.notify(
                f"Fallo de captura/visión (intento {attempt}/"
                f"{ctx.config.max_human_capture_retries}): {exc}"
            )
            time.sleep(ctx.config.human_capture_backoff_s)
    raise GameAbortedError(
        "Se agotaron los reintentos de captura de Visión en turno humano.",
        detail=last_exc,
    )


def play_human_turn(ctx: SessionContext, log: list) -> None:
    """M10_SPEC.md §4.2."""
    ctx.human.wait_for_human_move()
    move_to_home(ctx)  # confirmar brazo fuera de la vista de la cámara

    side_to_move = "w" if ctx.board.turn == chess.WHITE else "b"
    vision_input = _capture_vision_input(ctx, side_to_move)

    board_before = ctx.board.copy()
    try:
        move = ctx.ports.parse_vision_input(vision_input, ctx.board)
    except IllegalStateError as exc:
        raise GameAbortedError(
            "La matriz detectada por Visión no corresponde a ningún "
            "movimiento humano legal.",
            detail=exc,
        ) from exc

    move_result = ctx.ports.build_move_result(ctx.board, move, board_before)
    log.append(move_result)


def _get_best_move_with_restart(ctx: SessionContext):
    try:
        return ctx.ports.get_best_move(
            ctx.board, ctx.engine, think_time=ctx.config.engine_think_time_s
        )
    except EngineError as exc:
        ctx.human.notify(
            f"Fallo del engine, reintentando una vez tras reiniciarlo: {exc}"
        )
        try:
            ctx.engine = ctx.ports.init_engine(ctx.config.stockfish_path)
            return ctx.ports.get_best_move(
                ctx.board, ctx.engine, think_time=ctx.config.engine_think_time_s
            )
        except EngineError as exc2:
            raise GameAbortedError(
                "El engine no responde tras reiniciarlo.", detail=exc2
            ) from exc2


def _verify_with_manual_correction(ctx: SessionContext, expected_matrix):
    """M10_SPEC.md §5, fila `PhysicalStateMismatchError`: pausa + espera
    corrección manual + reverifica, hasta `max_manual_correction_cycles`.
    Un fallo de *captura* (VerificationCaptureError/VisionError) no es
    corregible moviendo piezas — se aborta directamente."""

    def frame_provider():
        return ctx.ports.fetch_frame(ctx.config.esp32_cam_url, 5.0)

    last_exc = None
    for cycle in range(1, ctx.config.max_manual_correction_cycles + 1):
        try:
            return ctx.ports.verify_move(
                expected_matrix,
                frame_provider,
                ctx.ports.piece_model,
                ctx.orientation,
                "w" if ctx.board.turn == chess.WHITE else "b",
                ctx.verification_config,
            )
        except (VerificationCaptureError, VisionError) as exc:
            raise GameAbortedError(
                "Fallo de captura durante verificación (cámara/conexión) — "
                "no es corregible reacomodando piezas en el tablero.",
                detail=exc,
            ) from exc
        except PhysicalStateMismatchError as exc:
            last_exc = exc
            mismatches = getattr(getattr(exc, "result", None), "mismatches", None)
            ctx.human.wait_for_confirmation(
                f"Discrepancia física detectada (ciclo {cycle}/"
                f"{ctx.config.max_manual_correction_cycles}): {mismatches}. "
                "Corregí el tablero manualmente."
            )
    raise GameAbortedError(
        "Se agotaron los ciclos de corrección manual sin lograr verificación exitosa.",
        detail=last_exc,
    )


def play_motor_turn(ctx: SessionContext, log: list) -> None:
    """M10_SPEC.md §4.3."""
    board_before = ctx.board.copy()
    color = "w" if board_before.turn == chess.WHITE else "b"

    move = _get_best_move_with_restart(ctx)
    ctx.board.push(move)
    move_result = ctx.ports.build_move_result(ctx.board, move, board_before)

    if move_result.is_promotion:
        try:
            ctx.inventory.ensure_available(color)
        except SpareQueenUnavailableError:
            ctx.human.wait_for_replenishment(color)
            ctx.inventory.replenish(color)

    try:
        physical_plan = ctx.ports.plan_move(move_result, board_before)
    except UnsupportedPromotionError as exc:
        raise GameAbortedError(
            "Subpromoción no soportada físicamente en v1 (solo Dama).", detail=exc
        ) from exc

    trajectory = ctx.ports.plan_trajectory(physical_plan, ctx.joint_map)

    try:
        ctx.ports.execute_trajectory(
            trajectory,
            ctx.ports.actuator_driver,
            ctx.ports.actuator_calibration,
            ctx.actuator_config,
        )
    except TrajectoryExecutionError as exc:
        raise GameAbortedError(
            "Fallo de ejecución física. El brazo queda congelado en la "
            "última posición confirmada — requiere intervención humana.",
            detail=exc,
        ) from exc

    move_to_home(ctx)

    expected_matrix = ctx.ports.board_to_matrix(ctx.board)
    _verify_with_manual_correction(ctx, expected_matrix)

    if move_result.is_promotion:
        ctx.inventory.consume(color)

    log.append(move_result)


def run_game(
    config: M10Config, ports: OrchestratorPorts, human: HumanInterface
) -> GameResult:
    """Punto de entrada principal (M10_SPEC.md §4)."""
    ctx = setup_session(config, ports, human)
    log: list = []
    try:
        game_status = "ongoing"
        while not _is_terminal(game_status):
            if _is_robot_turn(ctx.board, config.robot_color):
                play_motor_turn(ctx, log)
            else:
                play_human_turn(ctx, log)
            game_status = log[-1].game_status
        return GameResult(
            final_status=game_status, final_fen=ctx.board.fen(), move_log=log
        )
    finally:
        teardown_session(ctx)
