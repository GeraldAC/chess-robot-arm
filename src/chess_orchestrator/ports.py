"""chess_orchestrator.ports — puntos de integración con M0-M9.

``chess_orchestrator`` no importa M0-M9 a nivel de módulo en su lógica
de control (``session.py`` / ``game_loop.py``); recibe un
``OrchestratorPorts`` con referencias a las funciones/objetos reales.
Esto permite:

  - testear el loop de orquestación con fakes, sin hardware ni el resto
    del repo instalado (ver ``tests/conftest.py``);
  - intercambiar ``ActuatorDriver`` real <-> simulado, igual que ya hace
    M8 con ``SerialActuatorDriver``/``SimulatedActuatorDriver``.

``default_ports()`` arma el bundle con las funciones reales del
proyecto. Hace los imports en el cuerpo de la función (no a nivel de
módulo) para que importar ``chess_orchestrator`` no falle si el resto
del repo todavía no está en el PYTHONPATH.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .config import M10Config


@dataclass
class OrchestratorPorts:
    # M1 (recepción) + M2/M3
    fetch_frame: Callable[[str, float], Any]
    calibrate_orientation: Callable[..., Any]
    process_frame: Callable[..., Any]
    piece_model: Any

    # M4/5
    init_engine: Callable[[str], Any]
    get_best_move: Callable[..., Any]
    parse_vision_input: Callable[..., Any]
    build_move_result: Callable[..., Any]
    board_to_matrix: Callable[..., Any]

    # M6
    plan_move: Callable[..., Any]

    # M7
    build_joint_map: Callable[..., Any]
    load_joint_map_session: Callable[[str], Any]
    save_joint_map_session: Callable[[Any, str], None]
    plan_trajectory: Callable[..., Any]

    # M8
    execute_trajectory: Callable[..., Any]
    actuator_driver: Any
    actuator_calibration: Any

    # M9
    verify_move: Callable[..., Any]

    # M0
    load_calibration_session: Callable[[str], Any]


def default_ports(config: M10Config) -> OrchestratorPorts:
    """Bundle de producción: importa los módulos reales del proyecto.

    ⚠️ ADAPTAR antes de integrar (M10_SPEC.md §10):

    - ``fetch_frame`` no está exportado en ``chess_vision/__init__.py``
      (M1_SPEC_M10.md) — se importa por ruta interna hasta que se
      corrija.
    - La carga de ``piece_model`` (pesos YOLOv8m) no está documentada en
      ningún ``*_SPEC_M10.md`` — se asume ``ultralytics.YOLO(path)`` por
      ser la biblioteca típica para pesos ``.pt`` de YOLOv8. Confirmar
      contra el código real de ``chess_vision``.
    """
    from ultralytics import YOLO  # type: ignore  # ver nota ADAPTAR arriba

    from chess_actuators import (
        SerialActuatorDriver,
        execute_trajectory,
        load_actuator_calibration,
    )
    from chess_brain import (
        board_to_matrix,
        build_move_result,
        get_best_move,
        init_engine,
        parse_vision_input,
    )
    from chess_calibration import load_calibration_session
    from chess_kinematics import (
        build_joint_map,
        load_joint_map_session,
        plan_trajectory,
        save_joint_map_session,
    )
    from chess_planner import plan_move
    from chess_verification import verify_move
    from chess_vision import calibrate_orientation, process_frame
    from chess_vision.camera_capture import fetch_frame

    return OrchestratorPorts(
        fetch_frame=fetch_frame,
        calibrate_orientation=calibrate_orientation,
        process_frame=process_frame,
        piece_model=YOLO(config.piece_model_path),
        init_engine=init_engine,
        get_best_move=get_best_move,
        parse_vision_input=parse_vision_input,
        build_move_result=build_move_result,
        board_to_matrix=board_to_matrix,
        plan_move=plan_move,
        build_joint_map=build_joint_map,
        load_joint_map_session=load_joint_map_session,
        save_joint_map_session=save_joint_map_session,
        plan_trajectory=plan_trajectory,
        execute_trajectory=execute_trajectory,
        actuator_driver=SerialActuatorDriver(config.serial_port),
        actuator_calibration=load_actuator_calibration(
            config.actuator_calibration_path
        ),
        verify_move=verify_move,
        load_calibration_session=load_calibration_session,
    )
