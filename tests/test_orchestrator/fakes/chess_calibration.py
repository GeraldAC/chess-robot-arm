"""Doble de prueba de chess_calibration (M0). NO es la implementación
real — solo modela el contrato público documentado en M0_SPEC_M10.md
para poder ejercitar la lógica de chess_orchestrator sin hardware."""


class CalibrationSessionNotFoundError(Exception):
    pass


class IncompleteCalibrationInputError(Exception):
    pass


class InvalidBoardGeometryError(Exception):
    pass


# Sesiones "guardadas" simuladas, keyed por path — permite a los tests
# forzar el camino feliz o el de CalibrationSessionNotFoundError.
_SESSIONS: dict[str, dict] = {}


def _fake_calibration_map() -> dict:
    # 64 casillas + 4 zonas + HOME (ver M10_SPEC.md §3).
    squares = [f"{f}{r}" for f in "abcdefgh" for r in "12345678"]
    zones = ["DISCARD_WHITE", "DISCARD_BLACK", "SPARE_WHITE", "SPARE_BLACK", "HOME"]
    return {loc: (0.0, 0.0, 0.0) for loc in squares + zones}


def register_session(path: str) -> None:
    """Helper de test (no forma parte del contrato real de M0)."""
    _SESSIONS[path] = _fake_calibration_map()


def load_calibration_session(path: str) -> dict:
    if path not in _SESSIONS:
        raise CalibrationSessionNotFoundError(path)
    return _SESSIONS[path]


def save_calibration_session(calibration_map: dict, path: str) -> None:
    _SESSIONS[path] = calibration_map


def build_calibration_map(
    corners, zones, expected_square_size_mm, tolerance_mm=5.0
) -> dict:
    return _fake_calibration_map()
