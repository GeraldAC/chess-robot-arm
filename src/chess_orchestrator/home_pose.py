"""chess_orchestrator.home_pose — deriva HOME_POSE (M10_SPEC.md §3).

Pose única de home/parking y de verificación, derivada geométricamente
a partir de las casillas de esquina ya calibradas por M0 (``a1``,
``a8``, ``h1``, ``h8``) — sin requerir una nueva medición física ni
modificar ``chess_calibration``.

⚠️ Riesgos residuales que este módulo NO resuelve (ver M10_SPEC.md §3):
un punto fuera del *bounding box* del tablero en XY no garantiza
ausencia de oclusión/sombra sobre la cámara real — eso depende de FOV,
altura de montaje y geometría del brazo. La validación empírica
obligatoria vive en ``session.py`` (``_validate_home_pose_empirically``),
no acá.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Literal

from .shims import ArmPoint

HOME_POSE_KEY = "HOME_POSE"

ReferenceEdge = Literal["a1-h1", "a1-a8", "h1-h8", "a8-h8"]

_EDGE_CORNERS: dict[ReferenceEdge, tuple[str, str]] = {
    "a1-h1": ("a1", "h1"),
    "a1-a8": ("a1", "a8"),
    "h1-h8": ("h1", "h8"),
    "a8-h8": ("a8", "h8"),
}

_REQUIRED_CORNERS = ("a1", "a8", "h1", "h8")


def _midpoint(a: ArmPoint, b: ArmPoint) -> ArmPoint:
    return ArmPoint(
        x_mm=(a.x_mm + b.x_mm) / 2,
        y_mm=(a.y_mm + b.y_mm) / 2,
        z_mm=(a.z_mm + b.z_mm) / 2,
    )


def _board_center(calibration_map: Mapping[str, ArmPoint]) -> ArmPoint:
    corners = [calibration_map[k] for k in _REQUIRED_CORNERS]
    return ArmPoint(
        x_mm=sum(c.x_mm for c in corners) / 4,
        y_mm=sum(c.y_mm for c in corners) / 4,
        z_mm=sum(c.z_mm for c in corners) / 4,
    )


def derive_home_pose(
    calibration_map: Mapping[str, ArmPoint],
    *,
    reference_edge: ReferenceEdge = "a1-h1",
    safe_view_margin_mm: float = 50.0,
    travel_height_mm: float | None = None,
) -> ArmPoint:
    """Calcula un ``ArmPoint`` fuera del área del tablero.

    Extrapola, desde el centro del tablero hacia el punto medio de la
    arista de referencia, una distancia adicional de
    ``safe_view_margin_mm`` más allá de esa arista. No usa ninguna
    ubicación no calibrada — solo las 4 esquinas ya existentes en
    ``calibration_map`` (M0).

    Lanza ``KeyError`` si falta alguna esquina requerida, y
    ``ValueError`` si el centro coincide con el punto medio de la arista
    (geometría degenerada, no se puede derivar una dirección).
    """
    missing = [c for c in _REQUIRED_CORNERS if c not in calibration_map]
    if missing:
        raise KeyError(
            f"calibration_map no contiene la(s) esquina(s) requerida(s): {missing}"
        )

    a_key, b_key = _EDGE_CORNERS[reference_edge]
    edge_midpoint = _midpoint(calibration_map[a_key], calibration_map[b_key])
    center = _board_center(calibration_map)

    dx = edge_midpoint.x_mm - center.x_mm
    dy = edge_midpoint.y_mm - center.y_mm
    norm = (dx**2 + dy**2) ** 0.5
    if norm == 0:
        raise ValueError(
            "El centro del tablero coincide con el punto medio de la arista de "
            "referencia; no se puede derivar una dirección de extrapolación. "
            "Probar con otra 'reference_edge'."
        )
    ux, uy = dx / norm, dy / norm

    z = travel_height_mm if travel_height_mm is not None else edge_midpoint.z_mm

    return ArmPoint(
        x_mm=edge_midpoint.x_mm + ux * safe_view_margin_mm,
        y_mm=edge_midpoint.y_mm + uy * safe_view_margin_mm,
        z_mm=z,
    )


def inject_home_pose(
    calibration_map: Mapping[str, ArmPoint], home_pose: ArmPoint
) -> dict[str, ArmPoint]:
    """Devuelve una **copia** de ``calibration_map`` con ``HOME_POSE_KEY``
    agregada (no muta el original).

    Se agrega antes de invocar ``build_joint_map`` (M7) para que el
    ``JointMap`` resultante incluya sus ángulos precalculados como
    cualquier otra ubicación.

    ⚠️ Riesgo abierto (M10_SPEC.md §3): confirmar que
    ``build_calibration_map``/``build_joint_map`` aceptan una clave
    fuera del conjunto fijo de 68 (64 casillas + 4 ``Zone``). Si la
    rechazan, este punto de inyección debe reemplazarse por un
    ``JointMap`` paralelo, calculado con las mismas herramientas de IK
    pero fuera de ``build_joint_map`` estándar.
    """
    new_map = dict(calibration_map)
    new_map[HOME_POSE_KEY] = home_pose
    return new_map
