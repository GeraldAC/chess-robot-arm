"""Registra los dobles de prueba (tests/fakes/) en sys.path ANTES de que
se importe chess_orchestrator, para poder ejercitar la lógica real de M10
sin depender de que M0-M9 estén instalados como paquetes reales.

IMPORTANTE: estos fakes no son las implementaciones reales de M0-M9 —
modelan únicamente el contrato público documentado en cada *_SPEC_M10.md.
Antes de integrar contra el código real, estos tests deben re-ejecutarse
sustituyendo los fakes por los paquetes reales (mismos nombres de import,
por diseño)."""

# import sys
# from pathlib import Path

# _ROOT = Path(__file__).resolve().parent.parent
# _FAKES = _ROOT / "tests" / "test_orchestrator" / "fakes"
# _SRC = _ROOT / "src"

# for path in (_FAKES, _SRC):
#     if str(path) not in sys.path:
#         sys.path.insert(0, str(path))
