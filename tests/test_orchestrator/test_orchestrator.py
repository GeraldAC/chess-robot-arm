"""Tests de chess_orchestrator (M10) contra los dobles de prueba en
tests/fakes/. Validan la máquina de estados y la política de manejo de
errores del M10_SPEC.md — no son tests de integración contra hardware
real ni contra el código real de M0-M9 (ver conftest.py)."""

import dataclasses

import pytest

from chess_orchestrator import (
    bootstrap_session,
    play_turn_engine,
    play_turn_human,
    run_game,
)
from chess_orchestrator.orchestrator_recovery import apply_recovery_action
from chess_orchestrator.orchestrator_types import (
    OrchestratorStatus,
    PauseReason,
    SessionBootstrapError,
    SessionConfig,
)
from chess_vision.vision_types import BoardNotFoundError
from test_orchestrator.fakes import chess_actuators as fake_actuators
from test_orchestrator.fakes import chess_brain as fake_brain
from test_orchestrator.fakes import chess_calibration as fake_calibration
from test_orchestrator.fakes import chess_kinematics as fake_kinematics
from test_orchestrator.fakes import chess_verification as fake_verification
from test_orchestrator.fakes.chess_vision import camera_capture as fake_camera_capture
from test_orchestrator.fakes.chess_vision import pipeline as fake_pipeline

CALIBRATION_PATH = "calibration_session.json"
JOINT_MAP_PATH = "joint_map_session.json"
ACTUATOR_CAL_PATH = "actuator_calibration.yaml"


@pytest.fixture(autouse=True)
def _reset_fakes():
    """Cada test arranca con los dobles en su estado por defecto."""
    fake_brain.reset_flags()
    fake_verification.force_next_outcome("MATCH")
    fake_calibration._SESSIONS.clear()
    fake_calibration.register_session(CALIBRATION_PATH)
    fake_kinematics._JOINT_MAP_SESSIONS.clear()
    fake_actuators._CALIBRATIONS.clear()
    fake_actuators.register_calibration(ACTUATOR_CAL_PATH)
    fake_actuators.force_next_execution_failure(False)
    fake_pipeline._PROCESS_FRAME_FAILURE_QUEUE.clear()
    fake_pipeline._FORCE_ORIENTATION_FAILURE["exc"] = None
    fake_camera_capture._FORCE_FAILURE["value"] = False
    yield


def _base_config(robot_color: str = "b") -> SessionConfig:
    return SessionConfig(
        robot_color=robot_color,
        calibration_session_path=CALIBRATION_PATH,
        joint_map_session_path=JOINT_MAP_PATH,
        actuator_calibration_path=ACTUATOR_CAL_PATH,
        esp32_cam_url="http://192.168.0.50/capture",
        piece_model_path="fake-model.pt",
        stockfish_path="/usr/bin/fake-stockfish",
        serial_port=None,  # SimulatedActuatorDriver
        actuator_config=fake_actuators.ActuatorConfig,
    )


# ---------------------------------------------------------------------
# Bootstrap (M10_SPEC.md §6)
# ---------------------------------------------------------------------


def test_bootstrap_fail_fast_sin_sesion_de_calibracion():
    config = dataclasses.replace(
        _base_config(), calibration_session_path="no-existe.json"
    )

    with pytest.raises(SessionBootstrapError) as exc_info:
        bootstrap_session(config)
    assert exc_info.value.step == "calibracion"


def test_bootstrap_falla_si_falta_home_en_calibracion(monkeypatch):
    # Simula una CalibrationMap sin HOME (contrato actual de M0/M7 antes
    # de la extensión pedida en M10_SPEC.md §3).
    incomplete_map = {
        loc: (0.0, 0.0, 0.0)
        for loc in [f"{f}{r}" for f in "abcdefgh" for r in "12345678"]
    }
    fake_calibration._SESSIONS[CALIBRATION_PATH] = incomplete_map

    with pytest.raises(SessionBootstrapError) as exc_info:
        bootstrap_session(_base_config())
    assert exc_info.value.step == "mapa_articular"


@pytest.mark.parametrize(
    "robot_color,expected_status",
    [
        ("b", OrchestratorStatus.WAITING_HUMAN_MOVE),
        ("w", OrchestratorStatus.ENGINE_THINKING),
    ],
)
def test_bootstrap_asigna_estado_inicial_segun_color(robot_color, expected_status):
    ctx = bootstrap_session(_base_config(robot_color=robot_color))
    assert ctx.status == expected_status
    assert ctx.driver.connected is True


# ---------------------------------------------------------------------
# Ciclo feliz (M10_SPEC.md §7, §8)
# ---------------------------------------------------------------------


def test_un_ciclo_completo_humano_y_motor_sin_fallos():
    ctx = bootstrap_session(_base_config(robot_color="b"))  # humano abre
    assert ctx.status == OrchestratorStatus.WAITING_HUMAN_MOVE

    # Turno humano: 1 medio-movimiento aplicado, sin fallos.
    status_after_human = play_turn_human(ctx)
    assert status_after_human == OrchestratorStatus.ENGINE_THINKING
    assert ctx.board.fullmove_number >= 1
    assert ctx.last_move_result.game_status == "ongoing"

    # Turno del motor: planifica (M6), ejecuta (M8) y verifica (M9) sin
    # fallos -> vuelve a WAITING_HUMAN_MOVE.
    fake_brain.force_game_status("ongoing")
    status_after_engine = play_turn_engine(ctx)
    assert status_after_engine == OrchestratorStatus.WAITING_HUMAN_MOVE
    assert ctx.pause is None


def test_robot_abre_la_partida_sin_leer_vision_antes(monkeypatch):
    def _fail_process_frame(*args, **kwargs):
        pytest.fail("No debería leerse Visión antes de la primera jugada del robot")

    ctx = bootstrap_session(_base_config(robot_color="w"))
    assert ctx.status == OrchestratorStatus.ENGINE_THINKING
    # Forzamos jaque mate en la propia jugada del robot para terminar rápido.
    fake_brain.force_game_status("checkmate")
    monkeypatch.setattr(fake_pipeline, "process_frame", _fail_process_frame)

    final_status = run_game(ctx, resolve_pause=lambda pause: pytest.fail(str(pause)))
    assert final_status == OrchestratorStatus.GAME_OVER


# ---------------------------------------------------------------------
# Recuperación unificada: TRAJECTORY_FAILURE / PHYSICAL_MISMATCH (§2.2, §9)
# ---------------------------------------------------------------------


def test_fallo_de_trayectoria_pausa_y_reverificar_resuelve():
    ctx = bootstrap_session(_base_config(robot_color="w"))
    fake_brain.force_game_status("checkmate")  # termina apenas se resuelva
    fake_actuators.force_next_execution_failure(True)

    actions_taken = []

    def resolve(pause):
        actions_taken.append(pause.reason)
        assert pause.reason == PauseReason.TRAJECTORY_FAILURE
        assert pause.available_actions == ("reverificar", "abortar")
        return "reverificar"

    final_status = run_game(ctx, resolve_pause=resolve)
    assert actions_taken == [PauseReason.TRAJECTORY_FAILURE]
    assert final_status == OrchestratorStatus.GAME_OVER


def test_mismatch_fisico_pausa_y_abortar_termina_la_sesion():
    ctx = bootstrap_session(_base_config(robot_color="w"))
    fake_verification.force_next_outcome("MISMATCH")

    final_status = run_game(ctx, resolve_pause=lambda pause: "abortar")
    assert final_status == OrchestratorStatus.ABORTED


def test_fallo_de_captura_en_verificacion_permite_reverificar():
    ctx = bootstrap_session(_base_config(robot_color="w"))
    fake_brain.force_game_status("checkmate")
    fake_verification.force_next_outcome("CAPTURE_ERROR")

    final_status = run_game(ctx, resolve_pause=lambda pause: "reverificar")
    assert final_status == OrchestratorStatus.GAME_OVER


# ---------------------------------------------------------------------
# UNSUPPORTED_PROMOTION (§2.4 / §9.2): solo "abortar" disponible
# ---------------------------------------------------------------------

_FEN_PEON_A_UN_PASO_DE_CORONAR = "4k3/1P6/8/8/8/8/8/7K w - - 0 1"


def test_subpromocion_no_soportada_solo_permite_abortar():
    ctx = bootstrap_session(_base_config(robot_color="w"))
    ctx.board.set_fen(_FEN_PEON_A_UN_PASO_DE_CORONAR)
    fake_brain.force_promotion("R")

    seen_actions = []

    def resolve(pause):
        seen_actions.append(pause.available_actions)
        assert pause.reason == PauseReason.UNSUPPORTED_PROMOTION
        return "abortar"

    final_status = run_game(ctx, resolve_pause=resolve)
    assert seen_actions == [("abortar",)]
    assert final_status == OrchestratorStatus.ABORTED


def test_apply_recovery_action_rechaza_accion_no_disponible():
    ctx = bootstrap_session(_base_config(robot_color="w"))
    ctx.board.set_fen(_FEN_PEON_A_UN_PASO_DE_CORONAR)
    fake_brain.force_promotion("N")
    run_game(ctx, resolve_pause=lambda pause: "abortar")
    # ctx.status ya es ABORTED -> ctx.pause sigue siendo el de la última
    # pausa vista; probamos el rechazo de una acción inválida directamente.
    with pytest.raises(ValueError):
        apply_recovery_action(ctx, "reverificar")


# ---------------------------------------------------------------------
# ENGINE_FAILURE (§9.2): reintentar_motor
# ---------------------------------------------------------------------


def test_fallo_de_motor_pausa_y_reintentar_motor_resuelve():
    ctx = bootstrap_session(_base_config(robot_color="w"))
    fake_brain.force_engine_error(True)
    fake_brain.force_game_status("checkmate")

    calls = []

    def resolve(pause):
        calls.append(pause.reason)
        assert pause.reason == PauseReason.ENGINE_FAILURE
        fake_brain.force_engine_error(False)  # el operador "arregla" el motor
        return "reintentar_motor"

    final_status = run_game(ctx, resolve_pause=resolve)
    assert calls == [PauseReason.ENGINE_FAILURE]
    assert final_status == OrchestratorStatus.GAME_OVER


# ---------------------------------------------------------------------
# Turno humano: HUMAN_CAPTURE_FAILURE / ILLEGAL_HUMAN_STATE (§2.3, §7)
# ---------------------------------------------------------------------


def test_fallo_de_captura_en_turno_humano_agota_reintentos_y_pausa():
    ctx = bootstrap_session(_base_config(robot_color="b"))  # humano abre

    fake_pipeline.force_next_process_frame_failure(
        BoardNotFoundError("no se detectó el tablero")
    )
    # Con max_capture_retries=3 (default) se necesitan 4 fallos para agotar.
    for _ in range(3):
        fake_pipeline.force_next_process_frame_failure(
            BoardNotFoundError("no se detectó")
        )

    def resolve(pause):
        assert pause.reason == PauseReason.HUMAN_CAPTURE_FAILURE
        return "abortar"

    final_status = run_game(ctx, resolve_pause=resolve)
    assert final_status == OrchestratorStatus.ABORTED


def test_estado_ilegal_en_turno_humano_permite_reintentar_lectura():
    ctx = bootstrap_session(_base_config(robot_color="b"))
    fake_brain.force_illegal_state(True)

    def resolve(pause):
        assert pause.reason == PauseReason.ILLEGAL_HUMAN_STATE
        fake_brain.force_illegal_state(False)  # el operador confirma/corrige
        return "reintentar_lectura"

    fake_brain.force_game_status("checkmate")
    final_status = run_game(ctx, resolve_pause=resolve)
    assert final_status == OrchestratorStatus.GAME_OVER
