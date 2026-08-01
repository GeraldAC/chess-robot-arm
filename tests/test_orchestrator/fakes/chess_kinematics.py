"""Doble de prueba de chess_kinematics (M7). Ver nota en chess_calibration.py."""

from dataclasses import dataclass, field
from enum import Enum


class KinematicsError(Exception):
    pass


class UnreachableLocationError(KinematicsError):
    pass


class JointMapSessionNotFoundError(KinematicsError):
    pass


class GripperAction(str, Enum):
    OPEN = "OPEN"
    CLOSE = "CLOSE"
    HOLD = "HOLD"


class WaypointKind(str, Enum):
    TRANSIT = "TRANSIT"
    GRASP = "GRASP"


@dataclass(frozen=True)
class JointAngles:
    angles_deg: tuple[float, float, float, float, float] = (0, 0, 0, 0, 0)


@dataclass(frozen=True)
class ArmWaypoint:
    location: str
    joint_angles: JointAngles
    gripper: GripperAction
    kind: WaypointKind


ArmTrajectory = list  # list[ArmWaypoint]


@dataclass(frozen=True)
class LocationSolution:
    grasp: JointAngles = field(default_factory=JointAngles)
    transit: JointAngles = field(default_factory=JointAngles)


JointMap = dict  # dict[str, LocationSolution]


@dataclass(frozen=True)
class DEConfig:
    pass


_JOINT_MAP_SESSIONS: dict[str, JointMap] = {}


def build_joint_map(calibration_map: dict, *args, **kwargs) -> JointMap:
    return {loc: LocationSolution() for loc in calibration_map}


def save_joint_map_session(joint_map: JointMap, path: str) -> None:
    _JOINT_MAP_SESSIONS[path] = joint_map


def load_joint_map_session(path: str) -> JointMap:
    if path not in _JOINT_MAP_SESSIONS:
        raise JointMapSessionNotFoundError(path)
    return _JOINT_MAP_SESSIONS[path]


def plan_trajectory(physical_plan, joint_map: JointMap) -> ArmTrajectory:
    return [
        ArmWaypoint(
            location=transfer.destination,
            joint_angles=JointAngles(),
            gripper=GripperAction.OPEN,
            kind=WaypointKind.GRASP,
        )
        for transfer in physical_plan
    ]
