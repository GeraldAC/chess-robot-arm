"""chess_orchestrator.cli — ``chess-orchestrator`` (M10_SPEC.md §9)."""

from __future__ import annotations

import argparse
import sys
from dataclasses import fields

import yaml

from .config import M10Config
from .errors import GameAbortedError, SessionSetupError
from .game_loop import run_game
from .human_interface import ConsoleHumanInterface
from .ports import default_ports


def _load_config(path: str) -> M10Config:
    with open(path, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}

    valid_keys = {f.name for f in fields(M10Config)}
    unknown = set(raw) - valid_keys
    if unknown:
        raise SystemExit(
            f"Claves desconocidas en {path}: {sorted(unknown)}. "
            f"Claves válidas: {sorted(valid_keys)}"
        )
    return M10Config(**raw)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="chess-orchestrator")
    parser.add_argument("--config", required=True, help="Ruta a un YAML de M10Config")
    args = parser.parse_args(argv)

    config = _load_config(args.config)
    human = ConsoleHumanInterface()
    ports = default_ports(config)

    try:
        result = run_game(config, ports, human)
    except SessionSetupError as exc:
        print(f"No se pudo iniciar la sesión: {exc}", file=sys.stderr)
        return 1
    except GameAbortedError as exc:
        print(f"Partida abortada: {exc.reason}", file=sys.stderr)
        if exc.detail is not None:
            print(f"Detalle: {exc.detail}", file=sys.stderr)
        return 2

    print(f"Partida finalizada: {result.final_status} — FEN: {result.final_fen}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
