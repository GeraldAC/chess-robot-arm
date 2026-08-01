"""CLI de producto de chess_orchestrator (M10). Ver M10_SPEC.md §10.

    uv run chess-orchestrator --robot-color {w,b} \\
        --esp32-cam-url <url> --model <pt> --stockfish-path <path> \\
        --calibration-session <json> --joint-map-session <json> \\
        --actuator-calibration <yaml> [--serial-port COM3 | --simulate] \\
        [--think-time 1.0] [--square-size-mm <N>]

Código de salida: 0 si GAME_OVER, 1 si ABORTED o SessionBootstrapError.
"""

from __future__ import annotations

import argparse
import sys

from .orchestrator_loop import run_game
from .orchestrator_recovery import console_resolve_pause
from .orchestrator_session import bootstrap_session
from .orchestrator_types import (
    HumanCaptureConfig,
    OrchestratorStatus,
    SessionBootstrapError,
    SessionConfig,
)


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="chess-orchestrator")
    parser.add_argument("--robot-color", required=True, choices=["w", "b"])
    parser.add_argument("--esp32-cam-url", required=True)
    parser.add_argument("--model", dest="piece_model_path", required=True)
    parser.add_argument("--stockfish-path", required=True)
    parser.add_argument(
        "--calibration-session", dest="calibration_session_path", required=True
    )
    parser.add_argument(
        "--joint-map-session", dest="joint_map_session_path", required=True
    )
    parser.add_argument(
        "--actuator-calibration", dest="actuator_calibration_path", required=True
    )

    port_group = parser.add_mutually_exclusive_group(required=True)
    port_group.add_argument("--serial-port")
    port_group.add_argument("--simulate", action="store_true")

    parser.add_argument("--think-time", dest="think_time_s", type=float, default=1.0)
    parser.add_argument(
        "--square-size-mm", dest="expected_square_size_mm", type=float, default=None
    )
    parser.add_argument(
        "--capture-retries", dest="max_capture_retries", type=int, default=3
    )
    return parser


def _config_from_args(args: argparse.Namespace) -> SessionConfig:
    return SessionConfig(
        robot_color=args.robot_color,
        calibration_session_path=args.calibration_session_path,
        joint_map_session_path=args.joint_map_session_path,
        actuator_calibration_path=args.actuator_calibration_path,
        esp32_cam_url=args.esp32_cam_url,
        piece_model_path=args.piece_model_path,
        stockfish_path=args.stockfish_path,
        think_time_s=args.think_time_s,
        serial_port=None if args.simulate else args.serial_port,
        human_capture_config=HumanCaptureConfig(
            max_capture_retries=args.max_capture_retries
        ),
        expected_square_size_mm=args.expected_square_size_mm,
    )


def main(argv: list[str] | None = None) -> int:
    args = _build_arg_parser().parse_args(argv)
    config = _config_from_args(args)

    try:
        ctx = bootstrap_session(config)
    except SessionBootstrapError as exc:
        print(
            f"[ARRANQUE] No se pudo iniciar la sesión ({exc.step}): {exc.cause}",
            file=sys.stderr,
        )
        return 1

    try:
        final_status = run_game(ctx, resolve_pause=console_resolve_pause)
    finally:
        # Ciclo de vida del motor a cargo de M10 (M4_M5_SPEC_M10.md §3).
        ctx.engine.quit()

    if final_status == OrchestratorStatus.GAME_OVER:
        print(f"Partida finalizada: {ctx.last_move_result.game_status}")
        return 0

    print("Partida abortada por el operador.", file=sys.stderr)
    return 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
