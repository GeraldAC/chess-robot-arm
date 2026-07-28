"""chess_orchestrator.config — M10Config (M10_SPEC.md §7).

Los parámetros se agrupan por módulo de destino para evitar que un
mismo nombre ambiguo (p. ej. "retry_backoff_s") tape valores con
semántica y escala distintas en M8 (segundos, orden de 0.1s) vs. M9
(orden de 0.5s) vs. el turno humano (propio de M10).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from .home_pose import ReferenceEdge

Color = Literal["w", "b"]


@dataclass
class M10Config:
    # --- Identidad de partida ------------------------------------------------
    robot_color: Color

    # --- Red / hardware --------------------------------------------------------
    esp32_cam_url: str
    serial_port: str
    stockfish_path: str
    piece_model_path: str = "yolov8m_chess.pt"

    # --- Persistencia de sesión ---------------------------------------------
    calibration_session_path: str = "calibration_session.json"
    joint_map_session_path: str = "joint_map_session.json"
    actuator_calibration_path: str = "actuator_calibration.yaml"

    # --- Turno humano (propios de M10) --------------------------------------
    max_human_capture_retries: int = 3
    human_capture_backoff_s: float = 0.5

    # --- Motor / engine (propios de M10) -----------------------------------
    engine_think_time_s: float = 1.0
    engine_hard_timeout_s: float = 5.0

    # --- Corrección manual ante mismatch (propio de M10) --------------------
    max_manual_correction_cycles: int = 3

    # --- HOME_POSE (M10_SPEC.md §3) -----------------------------------------
    safe_view_margin_mm: float = 50.0
    reference_edge: ReferenceEdge = "a1-h1"
    home_travel_height_mm: float | None = None  # None => altura de la arista

    # --- Passthrough M2/3 (process_frame) -----------------------------------
    vision_confidence_threshold: float = 0.5

    # --- Passthrough M9 (VerificationConfig) --------------------------------
    verification_max_capture_retries: int = 3
    verification_max_mismatch_retries: int = 1
    verification_retry_backoff_s: float = 0.5
    verification_confidence_threshold: float = 0.5

    # --- Passthrough M8 (ActuatorConfig) -------------------------------------
    actuator_baudrate: int = 115200
    actuator_ack_timeout_s: float = 0.5
    actuator_max_retries: int = 3
    actuator_retry_backoff_s: float = 0.1
    actuator_max_joint_speed_deg_s: float = 60.0
    actuator_gripper_settle_s: float = 0.4
    actuator_first_move_settle_s: float = 2.0
