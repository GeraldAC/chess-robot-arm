"""chess_vision.board_detector — M2: detección del tablero —  OpenCV clásico (umbral OTSU, Canny,
HoughLinesP, contornos geométricos).

Este módulo NO deforma la imagen para detectar
piezas — solo calcula, para cada una de las 64 casillas, su
cuadrilátero en coordenadas de la imagen ORIGINAL (ver
compute_square_grid). La deformación (warp) queda disponible como
utilidad de diagnóstico/visualización, no como parte del pipeline de
detección.
"""

from __future__ import annotations

import cv2
import numpy as np

from chess_vision.vision_types import (
    BoardCorners,
    BoardNotFoundError,
    CameraOrientedGrid,
    RawFrame,
)
from chess_vision.vision_visualizer import plot_board_detection_debug


def detect_board_corners(
    frame: RawFrame,
    min_board_area_fraction: float = 0.15,
    plot: bool = False,
) -> BoardCorners:
    """Ubica las 4 esquinas extremas del tablero buscando el contorno
    exterior más grande de 4 lados en la imagen — el borde físico del
    tablero (vinilo/papel/madera) contra la mesa. NO depende de que
    las casillas internas estén completamente visibles, por lo que
    tolera piezas ocluyendo casillas interiores o incluso casillas
    cercanas a las esquinas.

    Requiere que exista contraste visible entre el material del
    tablero y la superficie donde está apoyado (mesa). Si tu tablero
    y tu mesa son del mismo color/textura, este método puede fallar
    — no fue validado contra esa condición.

    `min_board_area_fraction` es una fracción del área total de la
    imagen (no píxeles absolutos) — por eso no depende de la
    resolución de la cámara ni de la distancia de captura, a
    diferencia de la versión anterior.

    Lanza BoardNotFoundError si no se encuentra un contorno válido.
    """
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (9, 9), 0)
    edges = cv2.Canny(blurred, 40, 120)
    edges = cv2.dilate(edges, np.ones((5, 5), np.uint8), iterations=2)
    edges = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))

    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        raise BoardNotFoundError(
            "No se detectaron contornos en la imagen. ¿Buen contraste "
            "entre el tablero y la mesa?"
        )

    image_area = frame.shape[0] * frame.shape[1]
    contours = sorted(contours, key=cv2.contourArea, reverse=True)

    best_quad = None
    for contour in contours[:15]:
        area = cv2.contourArea(contour)
        if area < min_board_area_fraction * image_area:
            break  # ya ordenados desc.: ninguno más grande calificará

        hull = cv2.convexHull(contour)
        peri = cv2.arcLength(hull, True)
        for eps_factor in (0.02, 0.03, 0.05, 0.08):
            approx = cv2.approxPolyDP(hull, eps_factor * peri, True)
            if len(approx) == 4 and cv2.isContourConvex(approx):
                pts = approx.reshape(4, 2)
                if _has_plausible_board_aspect(pts):
                    best_quad = pts
                break
        if best_quad is not None:
            break

    if best_quad is None:
        raise BoardNotFoundError(
            "No se encontró un cuadrilátero exterior que cubra al menos "
            f"{min_board_area_fraction:.0%} de la imagen. Prueba bajando "
            "min_board_area_fraction si la cámara está más lejos del tablero."
        )

    br, tr, tl, bl = _order_quad_points(best_quad)
    corners = BoardCorners(top_left=tl, top_right=tr, bottom_left=bl, bottom_right=br)

    if plot:
        plot_board_detection_debug(frame=frame, edges=edges, corners=corners)

    return corners


def _has_plausible_board_aspect(pts: np.ndarray, tolerance: float = 2.5) -> bool:
    """Red de seguridad liviana: descarta cuadriláteros groseramente no
    cuadrados (p. ej. si el contorno más grande termina siendo el
    borde de la mesa entera en vez del tablero). No fue calibrado
    contra casos reales de falso positivo — ajustar si aparecen."""
    ordered = _order_quad_points(pts)  # br, tr, tl, bl
    _, tr, tl, bl = ordered
    top = np.linalg.norm(np.array(tr) - np.array(tl))
    left = np.linalg.norm(np.array(bl) - np.array(tl))
    if min(top, left) == 0:
        return False
    ratio = max(top, left) / min(top, left)
    return ratio <= tolerance


def _order_quad_points(pts: np.ndarray) -> list[tuple[int, int]]:
    """Ordena 4 puntos de un cuadrilátero en: bottomright, topright,
    topleft, bottomleft (mismo criterio que el proyecto de referencia)."""
    pts_list = [tuple(int(v) for v in p) for p in pts.tolist()]
    index_sorted = sorted(pts_list, key=lambda p: p[0], reverse=True)
    if index_sorted[0][1] < index_sorted[1][1]:
        index_sorted[0], index_sorted[1] = index_sorted[1], index_sorted[0]
    if index_sorted[2][1] > index_sorted[3][1]:
        index_sorted[2], index_sorted[3] = index_sorted[3], index_sorted[2]
    return index_sorted


def compute_square_grid(
    corners: BoardCorners,
    grid_size: int = 8,
    canvas_size: int = 1200,
) -> CameraOrientedGrid:
    """Calcula el cuadrilátero, EN COORDENADAS DE LA IMAGEN ORIGINAL,
    de cada una de las grid_size x grid_size casillas — sin deformar
    la imagen real.

    Estrategia: se calcula la homografía hacia un lienzo cuadrado
    plano de canvas_size x canvas_size, se genera ahí una grilla
    uniforme (trivial en espacio plano), y se retro-proyectan las
    esquinas de cada celda al espacio original con la homografía
    inversa (cv2.perspectiveTransform). Esto preserva la perspectiva
    real de cada casilla, lo cual importa porque las piezas se
    detectan sobre la imagen original (ver piece_classifier.py) —
    deformar la imagen distorsiona la apariencia 3D de las piezas
    altas de forma poco natural.
    """
    src = np.array(
        [
            corners.top_left,
            corners.top_right,
            corners.bottom_left,
            corners.bottom_right,
        ],
        dtype=np.float32,
    )
    dst = np.array(
        [[0, 0], [canvas_size, 0], [0, canvas_size], [canvas_size, canvas_size]],
        dtype=np.float32,
    )
    homography = cv2.getPerspectiveTransform(src, dst)
    inverse_homography = np.linalg.inv(homography)

    cell_size = canvas_size / grid_size
    grid: CameraOrientedGrid = []

    for row in range(grid_size):
        grid_row = []
        for col in range(grid_size):
            warped_quad = np.array(
                [
                    [col * cell_size, row * cell_size],
                    [(col + 1) * cell_size, row * cell_size],
                    [(col + 1) * cell_size, (row + 1) * cell_size],
                    [col * cell_size, (row + 1) * cell_size],
                ],
                dtype=np.float32,
            ).reshape(-1, 1, 2)
            original_quad = cv2.perspectiveTransform(warped_quad, inverse_homography)
            grid_row.append(
                tuple((float(pt[0][0]), float(pt[0][1])) for pt in original_quad)
            )
        grid.append(grid_row)

    return grid


def compute_homography(corners: BoardCorners, canvas_size: int = 1200) -> np.ndarray:
    """Utilidad de DIAGNÓSTICO/VISUALIZACIÓN — no forma parte del
    camino de detección (ver docstring del módulo). Útil para mostrar
    una vista cenital rectificada al usuario, p.ej. en el CLI."""
    src = np.array(
        [
            corners.top_left,
            corners.top_right,
            corners.bottom_left,
            corners.bottom_right,
        ],
        dtype=np.float32,
    )
    dst = np.array(
        [[0, 0], [canvas_size, 0], [0, canvas_size], [canvas_size, canvas_size]],
        dtype=np.float32,
    )
    return cv2.getPerspectiveTransform(src, dst)


def warp_to_topdown(
    frame: RawFrame, homography: np.ndarray, canvas_size: int = 1200
) -> np.ndarray:
    """Utilidad de DIAGNÓSTICO/VISUALIZACIÓN — ver compute_homography."""
    return cv2.warpPerspective(frame, homography, (canvas_size, canvas_size))
