"""Contratos internos de chess_verification (M9): tipos de datos y
excepciones para la verificación post-movimiento del estado físico del
tablero. Ver M9_SPEC.md §3 para el contrato completo.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from chess_brain.brain_types import VisionInput

Location = str
# Reutiliza la misma noción que el resto del proyecto ("a1".."h8"), pero
# chess_verification solo produce/consume casillas del tablero, nunca
# Zone (ver M9_SPEC.md §2.1: las zonas de descarte/repuesto quedan fuera
# de alcance de v1).


@dataclass(frozen=True)
class SquareMismatch:
    """Una discrepancia puntual entre lo esperado y lo detectado en una
    casilla."""

    square: Location
    expected: str | None
    actual: str | None


class VerificationStatus(str, Enum):
    MATCH = "MATCH"
    MISMATCH = "MISMATCH"


@dataclass(frozen=True)
class VerificationResult:
    """Contrato de salida M9 -> M10. Resume la comparación entre el
    estado esperado (chess_brain, tras aplicar la jugada del robot) y el
    estado real reportado por Visión tras la ejecución física. NO
    reemplaza a ExecutionReport (M8): ese resume qué se envió al
    microcontrolador; este resume qué se confirmó visualmente."""

    status: VerificationStatus
    mismatches: list[SquareMismatch] = field(default_factory=list)
    capture_attempts: int = 0
    mismatch_attempts: int = 0
    vision_input: VisionInput | None = None


@dataclass(frozen=True)
class VerificationConfig:
    """Parámetros de ejecución, expuestos como configuración en vez de
    constantes fijas — mismo patrón que ActuatorConfig (M8). Ver
    M9_SPEC.md §2.2 para el motivo de separar max_capture_retries de
    max_mismatch_retries."""

    max_capture_retries: int = 3
    max_mismatch_retries: int = 1
    retry_backoff_s: float = (
        0.5  # PLACEHOLDER — sin validar contra latencia real del pipeline de Visión
    )
    confidence_threshold: float = 0.5  # pasado tal cual a process_frame (M2-3)


class VerificationError(Exception):
    """Clase base de errores de contrato de chess_verification."""


class VerificationCaptureError(VerificationError):
    """Se agotaron max_capture_retries intentos sin lograr una lectura
    válida: BoardNotFoundError/LowConfidenceDetectionError persistentes
    de process_frame, o un VisionError persistente al obtener el frame
    (p. ej. fallo de conexión con la ESP32-CAM). Conserva la última
    excepción de chess_vision como __cause__."""


class PhysicalStateMismatchError(VerificationError):
    """El estado físico verificado -tras agotar max_mismatch_retries- no
    coincide con el esperado. Señal de flujo explícita para el
    Orquestador (M10): requiere intervención humana antes de continuar
    la partida, mismo patrón que TrajectoryExecutionError (M8) o
    IllegalStateError (M4). chess_verification NO intenta ninguna
    corrección automática (ver M9_SPEC.md §2.2)."""

    def __init__(self, result: VerificationResult) -> None:
        self.result = result
        super().__init__(
            f"{len(result.mismatches)} discrepancia(s) tras "
            f"{result.mismatch_attempts} recaptura(s)"
        )
