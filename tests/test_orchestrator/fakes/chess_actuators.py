"""Doble de prueba de chess_actuators (M8). Ver nota en chess_calibration.py."""

from dataclasses import dataclass


class ActuatorConnectionError(Exception):
    pass


class ActuatorCalibrationNotFoundError(Exception):
    pass


class ServoAngleOutOfRangeError(Exception):
    pass


class TrajectoryExecutionError(Exception):
    def __init__(self, message: str, partial_report=None):
        super().__init__(message)
        self.partial_report = partial_report


@dataclass(frozen=True)
class ActuatorCalibration:
    pass


@dataclass(frozen=True)
class ActuatorConfig:
    serial_port: str | None = None
    baudrate: int = 115200
    ack_timeout_s: float = 0.5
    max_retries: int = 3
    retry_backoff_s: float = 0.1
    max_joint_speed_deg_s: float = 60.0
    gripper_settle_s: float = 0.4
    first_move_settle_s: float = 2.0


@dataclass(frozen=True)
class ExecutionReport:
    trajectory_status: str
    waypoint_results: tuple = ()
    failed_at_index: int | None = None


class ActuatorDriver:  # protocolo mínimo
    def connect(self) -> None:
        raise NotImplementedError


class SimulatedActuatorDriver(ActuatorDriver):
    def __init__(self):
        self.connected = False

    def connect(self) -> None:
        self.connected = True


class SerialActuatorDriver(ActuatorDriver):
    def __init__(self, port: str):
        self.port = port
        self.connected = False

    def connect(self) -> None:
        self.connected = True


_CALIBRATIONS: dict[str, ActuatorCalibration] = {}


def register_calibration(path: str) -> None:
    _CALIBRATIONS[path] = ActuatorCalibration()


def load_actuator_calibration(path: str) -> ActuatorCalibration:
    if path not in _CALIBRATIONS:
        raise ActuatorCalibrationNotFoundError(path)
    return _CALIBRATIONS[path]


def save_actuator_calibration(calibration: ActuatorCalibration, path: str) -> None:
    _CALIBRATIONS[path] = calibration


# Hook de test: permite forzar que la próxima llamada falle.
_FORCE_NEXT_FAILURE = {"value": False}


def force_next_execution_failure(value: bool = True) -> None:
    _FORCE_NEXT_FAILURE["value"] = value


def execute_trajectory(trajectory, driver, calibration, config) -> ExecutionReport:
    if _FORCE_NEXT_FAILURE["value"]:
        _FORCE_NEXT_FAILURE["value"] = False
        raise TrajectoryExecutionError(
            "fallo simulado de ejecución",
            partial_report=ExecutionReport(
                trajectory_status="FAILED", failed_at_index=0
            ),
        )
    return ExecutionReport(trajectory_status="OK")
