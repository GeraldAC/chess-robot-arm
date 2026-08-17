from __future__ import annotations

import matplotlib.pyplot as plt
from matplotlib import patches

from chess_calibration.calibration_types import (
    CalibrationMap,
)

FILES = "abcdefgh"
RANKS = "12345678"


def plot_calibration_map(
    calibration_map: CalibrationMap, square_size_mm: float = 40.0
) -> None:
    """Visualiza en 2D el mapa de calibración del brazo robótico."""
    _, ax = plt.subplots(figsize=(10, 10))

    # 1. Calcular Origen y Tamaño Dinámicamente desde el mapa
    a1 = calibration_map.get("a1")
    a8 = calibration_map.get("a8")
    h1 = calibration_map.get("h1")

    # Calculamos el tamaño real del escaque basado en las coordenadas extremas
    if a1 and a8 and h1:
        sq_size_x = (a8.x_mm - a1.x_mm) / 7.0
        sq_size_y = (a1.y_mm - h1.y_mm) / 7.0
    else:
        sq_size_x = square_size_mm
        sq_size_y = square_size_mm

    x_start = a1.x_mm if a1 else 0.0
    y_start = a1.y_mm if a1 else 0.0

    board_x_min = x_start - sq_size_x / 2.0
    board_y_min = y_start - 7 * sq_size_y - sq_size_y / 2.0
    board_size_x = sq_size_x * 8
    board_size_y = sq_size_y * 8

    # 2. Dibujar el tablero con escaques claros y oscuros
    color_light = "#f0d9b5"
    color_dark = "#b58863"

    for row_idx in range(8):  # Filas 1-8 (Mapeadas al eje X)
        for col_idx in range(8):  # Columnas A-H (Mapeadas al eje Y, invertido)
            x_center = x_start + row_idx * sq_size_x
            y_center = y_start - col_idx * sq_size_y

            x_min = x_center - sq_size_x / 2.0
            y_min = y_center - sq_size_y / 2.0

            is_dark = (col_idx + row_idx) % 2 == 0
            square_color = color_dark if is_dark else color_light

            rect = patches.Rectangle(
                (x_min, y_min),
                sq_size_x,
                sq_size_y,
                facecolor=square_color,
                edgecolor="#8b6c42",
                linewidth=0.5,
                alpha=0.6,
                zorder=1,
            )
            ax.add_patch(rect)

    # Marco exterior del tablero
    board_outer = patches.Rectangle(
        (board_x_min, board_y_min),
        board_size_x,
        board_size_y,
        linewidth=2.5,
        edgecolor="#3a2510",
        facecolor="none",
        zorder=2,
        label="Borde Tablero",
    )
    ax.add_patch(board_outer)

    # 3. Coordenadas en los bordes del tablero (A-H en Y, 1-8 en X)
    for col_idx, file_ in enumerate(FILES):
        y_pos = y_start - col_idx * sq_size_y
        ax.text(
            board_x_min - 12,
            y_pos,
            file_.upper(),
            fontsize=10,
            fontweight="bold",
            ha="right",
            va="center",
        )
        ax.text(
            board_x_min + board_size_x + 12,
            y_pos,
            file_.upper(),
            fontsize=10,
            fontweight="bold",
            ha="left",
            va="center",
        )

    for row_idx, rank in enumerate(RANKS):
        x_pos = x_start + row_idx * sq_size_x
        ax.text(
            x_pos,
            board_y_min - 12,
            rank,
            fontsize=10,
            fontweight="bold",
            ha="center",
            va="top",
        )
        ax.text(
            x_pos,
            board_y_min + board_size_y + 12,
            rank,
            fontsize=10,
            fontweight="bold",
            ha="center",
            va="bottom",
        )

    # Banners de orientación de bandos (Rotados para ajustarse a X)
    board_center_y = board_y_min + board_size_y / 2.0

    ax.text(
        board_x_min - 38,
        board_center_y,
        "♔ LADO BLANCAS (Filas 1-2) ♔",
        fontsize=9,
        fontweight="bold",
        color="#1f4e79",
        ha="center",
        va="center",
        rotation=90,
        bbox={"boxstyle": "round,pad=0.3", "fc": "#e8f4f8", "ec": "#1f4e79", "lw": 1.2},
    )
    ax.text(
        board_x_min + board_size_x + 38,
        board_center_y,
        "♚ LADO NEGRAS (Filas 7-8) ♚",
        fontsize=9,
        fontweight="bold",
        color="#1a1a1a",
        ha="center",
        va="center",
        rotation=-90,
        bbox={"boxstyle": "round,pad=0.3", "fc": "#d9d9d9", "ec": "#1a1a1a", "lw": 1.2},
    )

    # 4. Zonas y Casillas
    board_x, board_y = [], []

    zone_styles = {
        "WHITE": {
            "marker_color": "#1f77b4",
            "fc": "#ffffff",
            "ec": "#1f77b4",
            "text_color": "#003366",
            "icon": "♔ ",
        },
        "BLACK": {
            "marker_color": "#2ca02c",
            "fc": "#262626",
            "ec": "#000000",
            "text_color": "#ffffff",
            "icon": "♚ ",
        },
        "DEFAULT": {
            "marker_color": "crimson",
            "fc": "#fff0f0",
            "ec": "crimson",
            "text_color": "crimson",
            "icon": "📍 ",
        },
    }

    for key, point in calibration_map.items():
        if len(key) == 2 and key[0] in FILES and key[1] in RANKS:
            board_x.append(point.x_mm)
            board_y.append(point.y_mm)
            ax.text(
                point.x_mm,
                point.y_mm - 5,
                key,
                fontsize=7,
                fontweight="bold",
                ha="center",
                va="center",
                color="#222222",
                zorder=5,
            )
        else:
            key_upper = key.upper()
            style = (
                zone_styles["WHITE"]
                if "WHITE" in key_upper
                else (
                    zone_styles["BLACK"]
                    if "BLACK" in key_upper
                    else zone_styles["DEFAULT"]
                )
            )

            ax.scatter(
                point.x_mm,
                point.y_mm,
                c=style["marker_color"],
                marker="D",
                s=100,
                edgecolors="black",
                linewidth=1,
                zorder=6,
            )

            display_text = f"{style['icon']}{key}\n({point.x_mm:.0f}, {point.y_mm:.0f}, z={point.z_mm:.0f})"

            # Posicionamiento dinámico de las etiquetas de zonas basado en Y
            va_align = "bottom" if point.y_mm >= 0 else "top"
            y_offset = 14 if point.y_mm >= 0 else -14

            ax.text(
                point.x_mm,
                point.y_mm + y_offset,
                display_text,
                fontsize=7.5,
                fontweight="bold",
                color=style["text_color"],
                ha="center",
                va=va_align,
                bbox={
                    "boxstyle": "round,pad=0.3",
                    "fc": style["fc"],
                    "ec": style["ec"],
                    "lw": 1.2,
                    "alpha": 0.95,
                },
                zorder=7,
            )

    ax.scatter(
        board_x,
        board_y,
        c="#d62728",
        marker="+",
        s=25,
        linewidths=1.0,
        label="Centros de Casilla",
        zorder=4,
    )

    # 5. Ajustes de límites y título
    ax.set_title(
        "M0: Mapa de Calibración del Espacio de Trabajo (Plano XY)",
        fontsize=12,
        fontweight="bold",
        pad=20,
    )
    ax.set_xlabel("Eje X del Brazo (mm)", fontsize=10, labelpad=8)
    ax.set_ylabel("Eje Y del Brazo (mm)", fontsize=10, labelpad=8)

    ax.set_aspect("equal", adjustable="box")

    # MÁRGENES DINÁMICOS: se ajustan al tamaño real del tablero calculado
    ax.set_xlim(board_x_min - 100, board_x_min + board_size_x + 100)
    ax.set_ylim(board_y_min - 100, board_y_min + board_size_y + 100)

    ax.grid(True, which="both", linestyle="--", alpha=0.25)

    ax.legend(
        loc="upper center",
        bbox_to_anchor=(0.5, -0.08),
        ncol=2,
        framealpha=0.9,
        fontsize=9,
    )

    plt.tight_layout()
    plt.show()
