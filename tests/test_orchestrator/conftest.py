"""tests/conftest.py — fakes de M0-M9, basados en los contratos
documentados en los ``*_SPEC_M10.md``. No son implementaciones reales
(no tenemos el código fuente de M0-M9 en este entorno) — solo
suficientes para ejercitar la lógica de orquestación de M10 de forma
aislada.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import chess
import pytest

from chess_orchestrator.config import M10Config
from chess_orchestrator.human_interface import HumanInterface
from chess_orchestrator.ports import OrchestratorPorts
from chess_orchestrator.shims import ArmPoint


# --------------------------------------------------------------------------
# CalibrationMap (M0) — tablero cuadrado simple, suficiente para geometría
# --------------------------------------------------------------------------
def make_fake_calibration_map(square_size_mm: float = 30.0, z_mm: float = 50.0) -> dict:
    files = "abcdefgh"
    ranks = "12345678"
    cal = {}
    for fi, f in enumerate(files):
        for ri, r in enumerate(ranks):
            cal[f"{f}{r}"] = ArmPoint(
                x_mm=fi * square_size_mm, y_mm=ri * square_size_mm, z_mm=z_mm
            )
    cal["DISCARD_WHITE"] = ArmPoint(-50.0, 0.0, z_mm)
    cal["DISCARD_BLACK"] = ArmPoint(-50.0, 210.0, z_mm)
    cal["SPARE_WHITE"] = ArmPoint(260.0, 0.0, z_mm)
    cal["SPARE_BLACK"] = ArmPoint(260.0, 210.0, z_mm)
    return cal


@dataclass
class FakeJointSolution:
    transit: Any = "TRANSIT_ANGLES"
    grasp: Any = "GRASP_ANGLES"


class FakeJointMap(dict):
    """dict[Location, FakeJointSolution] — build_joint_map (M7) fake."""


def fake_build_joint_map(calibration_map: dict, **kwargs) -> FakeJointMap:
    return FakeJointMap({loc: FakeJointSolution() for loc in calibration_map})


# --------------------------------------------------------------------------
# MoveResult (M4/5) fake
# --------------------------------------------------------------------------
@dataclass
class FakeMoveResult:
    move_uci: str
    from_square: str
    to_square: str
    piece: str = "P"
    is_capture: bool = False
    captured_piece: str | None = None
    is_castle: bool = False
    castle_side: str | None = None
    is_en_passant: bool = False
    is_promotion: bool = False
    promotion_piece: str | None = None
    resulting_fen: str = ""
    game_status: str = "ongoing"


def fake_build_move_result(
    board: chess.Board, move: chess.Move, board_before: chess.Board
) -> FakeMoveResult:
    return FakeMoveResult(
        move_uci=move.uci(),
        from_square=chess.square_name(move.from_square),
        to_square=chess.square_name(move.to_square),
        resulting_fen=board.fen(),
        game_status="checkmate" if board.is_checkmate() else "ongoing",
    )


def fake_board_to_matrix(board: chess.Board):
    return [[None] * 8 for _ in range(8)]  # contenido irrelevante para estos tests


# --------------------------------------------------------------------------
# Human interface fake (no bloqueante)
# --------------------------------------------------------------------------
class FakeHumanInterface(HumanInterface):
    def __init__(self):
        self.notifications: list[str] = []
        self.confirmations: list[str] = []

    def notify(self, message: str) -> None:
        self.notifications.append(message)

    def wait_for_human_move(self) -> None:
        pass

    def wait_for_confirmation(self, message: str) -> None:
        self.confirmations.append(message)

    def wait_for_replenishment(self, color: str) -> None:
        self.confirmations.append(f"replenish:{color}")


# --------------------------------------------------------------------------
# Fixtures
# --------------------------------------------------------------------------
@pytest.fixture
def calibration_map():
    return make_fake_calibration_map()


@pytest.fixture
def config(tmp_path) -> M10Config:
    return M10Config(
        robot_color="w",
        esp32_cam_url="http://fake-esp32/capture",
        serial_port="COM_FAKE",
        stockfish_path="/fake/stockfish",
        max_manual_correction_cycles=2,
        max_human_capture_retries=2,
        human_capture_backoff_s=0.0,
    )


@pytest.fixture
def human():
    return FakeHumanInterface()


def _fake_parse_vision_input(vision_input, board: chess.Board):
    """Fake de parse_vision_input (M4/5): infiere y aplica un movimiento
    legal sobre `board` (mutación), y devuelve el chess.Move — igual
    contrato que el real (M4_M5_SPEC_M10.md §3)."""
    move = next(iter(board.legal_moves))
    board.push(move)
    return move


@pytest.fixture
def base_ports(calibration_map):
    """Ports con happy-path por defecto; cada test override lo que necesite."""
    joint_map = fake_build_joint_map(
        {**calibration_map, "HOME_POSE": ArmPoint(-50.0, -50.0, 50.0)}
    )
    return OrchestratorPorts(
        fetch_frame=lambda url, timeout: object(),
        calibrate_orientation=lambda frame, piece_model: "ORIENTATION_0",
        process_frame=lambda *a, **kw: object(),
        piece_model="FAKE_MODEL",
        init_engine=lambda path: object(),
        get_best_move=lambda board, engine, think_time=1.0: next(
            iter(board.legal_moves)
        ),
        parse_vision_input=_fake_parse_vision_input,
        build_move_result=fake_build_move_result,
        board_to_matrix=fake_board_to_matrix,
        plan_move=lambda move_result, board_before: ["FAKE_PHYSICAL_PLAN"],
        build_joint_map=fake_build_joint_map,
        load_joint_map_session=lambda path: joint_map,
        save_joint_map_session=lambda jm, path: None,
        plan_trajectory=lambda physical_plan, joint_map: ["FAKE_TRAJECTORY"],
        execute_trajectory=lambda *a, **kw: "FAKE_EXECUTION_REPORT",
        actuator_driver="FAKE_DRIVER",
        actuator_calibration="FAKE_CALIBRATION",
        verify_move=lambda *a, **kw: "FAKE_VERIFICATION_RESULT",
        load_calibration_session=lambda path: calibration_map,
    )
