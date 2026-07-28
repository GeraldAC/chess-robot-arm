from __future__ import annotations

import chess
import pytest
from conftest import FakeMoveResult

from chess_actuators.actuator_types import ExecutionReport, ExecutionStatus
from chess_orchestrator.errors import GameAbortedError
from chess_orchestrator.game_loop import (
    _capture_vision_input,
    _is_robot_turn,
    _verify_with_manual_correction,
    play_human_turn,
    play_motor_turn,
    run_game,
)
from chess_orchestrator.inventory import SpareQueenInventory
from chess_orchestrator.session import SessionContext
from chess_orchestrator.shims import (
    ActuatorConfig,
    PhysicalStateMismatchError,
    TrajectoryExecutionError,
    VerificationCaptureError,
    VerificationConfig,
    VisionError,
)
from chess_verification.verification_types import (
    SquareMismatch,
    VerificationResult,
    VerificationStatus,
)


@pytest.fixture
def ctx(config, base_ports, human, calibration_map):
    return SessionContext(
        config=config,
        ports=base_ports,
        human=human,
        calibration_map=calibration_map,
        joint_map=base_ports.load_joint_map_session(config.joint_map_session_path),
        orientation="ORIENTATION_0",
        engine="FAKE_ENGINE",
        board=chess.Board(),
        inventory=SpareQueenInventory(),
        actuator_config=ActuatorConfig(serial_port=config.serial_port),
        verification_config=VerificationConfig(),
    )


# --------------------------------------------------------------------------
# _is_robot_turn
# --------------------------------------------------------------------------
def test_is_robot_turn_white_robot_white_to_move():
    assert _is_robot_turn(chess.Board(), "w") is True


def test_is_robot_turn_black_robot_white_to_move():
    assert _is_robot_turn(chess.Board(), "b") is False


# --------------------------------------------------------------------------
# turno motor — happy path
# --------------------------------------------------------------------------
def test_play_motor_turn_success(ctx):
    log = []
    play_motor_turn(ctx, log)

    assert len(ctx.board.move_stack) == 1
    assert len(log) == 1
    assert ctx.inventory.available("w") == 1  # sin promoción, no se toca


def test_play_motor_turn_trajectory_execution_error_aborts(ctx):
    # Creas el reporte parcial simulado
    mock_report = ExecutionReport(
        trajectory_status=ExecutionStatus.FAILED,
        failed_at_index=None,  # O el índice del waypoint que quieres simular que falló
        waypoint_results=[],
    )

    ctx.ports.execute_trajectory = _raise(
        TrajectoryExecutionError(mock_report)
    )  # servo timeout
    log = []
    with pytest.raises(GameAbortedError):
        play_motor_turn(ctx, log)
    assert log == []  # nunca se llegó a loguear la jugada


def test_play_motor_turn_promotion_consumes_spare(ctx):
    ctx.ports.build_move_result = lambda board, move, board_before: FakeMoveResult(
        move_uci=move.uci(),
        from_square=chess.square_name(move.from_square),
        to_square=chess.square_name(move.to_square),
        is_promotion=True,
        promotion_piece="Q",
        game_status="ongoing",
    )
    log = []
    play_motor_turn(ctx, log)
    assert ctx.inventory.available("w") == 0


def test_play_motor_turn_promotion_without_spare_asks_replenishment(ctx):
    ctx.inventory.consume("w")  # dejar el inventario en 0
    ctx.ports.build_move_result = lambda board, move, board_before: FakeMoveResult(
        move_uci=move.uci(),
        from_square=chess.square_name(move.from_square),
        to_square=chess.square_name(move.to_square),
        is_promotion=True,
        promotion_piece="Q",
        game_status="ongoing",
    )
    log = []
    play_motor_turn(ctx, log)
    assert "replenish:w" in ctx.human.confirmations
    assert ctx.inventory.available("w") == 0  # se repuso 1 y se consumió esa misma


# --------------------------------------------------------------------------
# verificación con corrección manual (M10_SPEC.md §5)
# --------------------------------------------------------------------------
def test_verify_mismatch_then_success_retries_once(ctx):
    calls = {"n": 0}

    def flaky_verify(*a, **kw):
        calls["n"] += 1
        if calls["n"] == 1:
            mock_result = VerificationResult(
                status=VerificationStatus.MISMATCH,
                mismatches=[SquareMismatch(square="e2", expected="P", actual=None)],
                mismatch_attempts=1,
            )
            exc = PhysicalStateMismatchError(mock_result)  # mismatch
            exc.result = type("R", (), {"mismatches": ["e2"]})()
            raise exc
        return "OK"

    ctx.ports.verify_move = flaky_verify
    result = _verify_with_manual_correction(ctx, expected_matrix=[[None] * 8] * 8)

    assert result == "OK"
    assert calls["n"] == 2
    assert len(ctx.human.confirmations) == 1


def test_verify_mismatch_exhausts_retries_aborts(ctx):

    mock_result = VerificationResult(
        status=VerificationStatus.MISMATCH,
        mismatches=[SquareMismatch(square="e2", expected="P", actual=None)],
        mismatch_attempts=2,
    )

    def always_mismatch(*a, **kw):
        raise PhysicalStateMismatchError(mock_result)  # still mismatched

    ctx.ports.verify_move = always_mismatch
    with pytest.raises(GameAbortedError):
        _verify_with_manual_correction(ctx, expected_matrix=[[None] * 8] * 8)

    # max_manual_correction_cycles=2 (fixture `config`) => 2 intentos, 2 confirmaciones
    assert len(ctx.human.confirmations) == ctx.config.max_manual_correction_cycles


def test_verify_capture_error_aborts_immediately_no_retry(ctx):
    calls = {"n": 0}

    def raise_capture_error(*a, **kw):
        calls["n"] += 1
        raise VerificationCaptureError("no se pudo capturar")

    ctx.ports.verify_move = raise_capture_error
    with pytest.raises(GameAbortedError):
        _verify_with_manual_correction(ctx, expected_matrix=[[None] * 8] * 8)

    assert calls["n"] == 1  # no es corregible reacomodando piezas: no reintenta


# --------------------------------------------------------------------------
# turno humano
# --------------------------------------------------------------------------
def test_play_human_turn_success(ctx):
    log = []
    play_human_turn(ctx, log)
    assert len(ctx.board.move_stack) == 1
    assert len(log) == 1


def test_capture_vision_input_retries_then_succeeds(ctx):
    calls = {"n": 0}

    def flaky_fetch(url, timeout):
        calls["n"] += 1
        if calls["n"] == 1:
            raise VisionError("wifi drop")
        return object()

    ctx.ports.fetch_frame = flaky_fetch
    result = _capture_vision_input(ctx, "w")

    assert calls["n"] == 2
    assert result is not None


def test_capture_vision_input_exhausts_retries_aborts(ctx):
    def always_fail(url, timeout):
        raise VisionError("wifi drop")

    ctx.ports.fetch_frame = always_fail
    with pytest.raises(GameAbortedError):
        _capture_vision_input(ctx, "w")


# --------------------------------------------------------------------------
# run_game — loop completo (setup/teardown reales del fixture `ctx`)
# --------------------------------------------------------------------------
def test_run_game_stops_on_terminal_status(
    config, base_ports, human, monkeypatch, calibration_map
):
    import chess_orchestrator.game_loop as game_loop_module

    teardown_calls = {"n": 0}

    fake_ctx = SessionContext(
        config=config,
        ports=base_ports,
        human=human,
        calibration_map=calibration_map,
        joint_map=base_ports.load_joint_map_session(config.joint_map_session_path),
        orientation="ORIENTATION_0",
        engine="FAKE_ENGINE",
        board=chess.Board(),
        inventory=SpareQueenInventory(),
        actuator_config=ActuatorConfig(serial_port=config.serial_port),
        verification_config=VerificationConfig(),
    )

    monkeypatch.setattr(game_loop_module, "setup_session", lambda *a, **kw: fake_ctx)

    def fake_teardown(ctx):
        teardown_calls["n"] += 1

    monkeypatch.setattr(game_loop_module, "teardown_session", fake_teardown)

    # Forzar jaque mate en la primera jugada del motor (robot_color="w").
    base_ports.build_move_result = lambda board, move, board_before: FakeMoveResult(
        move_uci=move.uci(),
        from_square=chess.square_name(move.from_square),
        to_square=chess.square_name(move.to_square),
        game_status="checkmate",
    )

    result = run_game(config, base_ports, human)

    assert result.final_status == "checkmate"
    assert len(result.move_log) == 1
    assert teardown_calls["n"] == 1


def test_run_game_calls_teardown_even_when_aborted(
    config, base_ports, human, monkeypatch, calibration_map
):
    import chess_orchestrator.game_loop as game_loop_module

    teardown_calls = {"n": 0}
    fake_ctx = SessionContext(
        config=config,
        ports=base_ports,
        human=human,
        calibration_map=calibration_map,
        joint_map=base_ports.load_joint_map_session(config.joint_map_session_path),
        orientation="ORIENTATION_0",
        engine="FAKE_ENGINE",
        board=chess.Board(),
        inventory=SpareQueenInventory(),
        actuator_config=ActuatorConfig(serial_port=config.serial_port),
        verification_config=VerificationConfig(),
    )
    monkeypatch.setattr(game_loop_module, "setup_session", lambda *a, **kw: fake_ctx)
    monkeypatch.setattr(
        game_loop_module,
        "teardown_session",
        lambda ctx: teardown_calls.__setitem__("n", teardown_calls["n"] + 1),
    )

    mock_report = ExecutionReport(
        trajectory_status=ExecutionStatus.FAILED,
        failed_at_index=0,
    )

    base_ports.execute_trajectory = _raise(
        TrajectoryExecutionError(mock_report)
    )  # servo timeout

    with pytest.raises(GameAbortedError):
        run_game(config, base_ports, human)

    assert teardown_calls["n"] == 1


def _raise(exc: Exception):
    def _fn(*a, **kw):
        raise exc

    return _fn
