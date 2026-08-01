# chess_orchestrator (M10) — Entrega de implementación

Implementación del paquete `chess_orchestrator` según `M10_SPEC.md`
(incluido en esta entrega), más una suite de tests que valida la
máquina de estados **sin hardware ni las implementaciones reales de
M0–M9**.

## Estructura

```text
src/chess_orchestrator/
├── __init__.py               # superficie pública
├── orchestrator_types.py     # vocabulario: estados, PauseContext, config, excepciones
├── orchestrator_session.py   # bootstrap de sesión (§6) + captura con reintento (§7.1) + pose HOME (§3)
├── orchestrator_loop.py      # ciclo por turno humano/motor (§7, §8) + super-loop run_game
├── orchestrator_recovery.py  # manejo unificado de pausa/intervención (§9)
└── orchestrator_main.py      # CLI (§10)

tests/
├── conftest.py                # registra tests/fakes/ en sys.path antes de importar chess_orchestrator
├── test_orchestrator.py       # 14 tests de la máquina de estados
└── fakes/                     # DOBLES DE PRUEBA de M0-M9, no las implementaciones reales
    ├── chess_calibration.py       (M0)
    ├── chess_kinematics.py        (M7)
    ├── chess_actuators.py         (M8)
    ├── chess_planner.py           (M6)
    ├── chess_verification.py      (M9)
    ├── chess_brain.py             (M4/M5)
    └── chess_vision/               (M1/M2/M3)
        ├── __init__.py
        ├── pipeline.py
        ├── vision_types.py
        └── camera_capture.py
```

## Cómo correr los tests

```powershell
cd chess-robot-arm
python -m pytest tests/ -v
```

Resultado actual: **14/14 passed**. Cubren: bootstrap fail-fast (M0/M7
faltantes), validación de la ubicación `HOME`, asignación de color
inicial (§2.1) en ambos sentidos, un ciclo humano+motor sin fallos, y
cada `PauseReason` de la tabla §9.2 con al menos una acción de
recuperación ejercitada (incluida la que debe rechazarse por `ValueError`
cuando no está disponible para ese motivo).

## (!) Qué es real y qué no en esta entrega

**Real:** los 6 archivos de `src/chess_orchestrator/`. Importan a M0-M9
por sus nombres de paquete documentados (`chess_calibration`,
`chess_vision.pipeline`, `chess_brain`, `chess_planner`,
`chess_kinematics`, `chess_actuators`, `chess_verification`) — al
integrar contra el repo real, estos imports deberían resolver sin
cambios de código, siempre y cuando esos paquetes estén instalados
(`uv pip install -e .` desde la raíz del repo real).

**NO real:** todo lo que está bajo `tests/fakes/`. Son dobles de prueba
que modelan el contrato público documentado en cada `*_SPEC_M10.md` —
firmas de funciones, excepciones y forma de los dataclasses — pero no
implementan la lógica real (no leen imágenes, no calculan cinemática
inversa, no mueven servos). Sirven para validar que **la máquina de
estados y la política de errores de M10 están bien encadenadas**, no
para validar M0-M9 en sí.

**Antes de integrar contra el código real, hay que:**

1. Sustituir `tests/fakes/` por los paquetes reales instalados (no
   tocar `chess_orchestrator/`, solo `conftest.py` deja de ser necesario).
2. Confirmar 3 supuestos que tomé por no estar 100% documentados en los
   `*_SPEC_M10.md` (marcados con `(!)` en el código):
   - `LocationSolution` expone un atributo `.transit` de tipo
     `JointAngles` (`orchestrator_session.move_to_home`).
   - `ActuatorDriver` es un tipo/protocolo exportado por `chess_actuators`
     (usado solo para _type hints_, no afecta el comportamiento en runtime).
   - `Orientation` se importa desde `chess_vision.vision_types`.
3. Implementar el cambio de integración pendiente en M0/M7 que pide
   `M10_SPEC.md` §3: agregar la ubicación `HOME` a `CalibrationMap`/
   `JointMap` (hoy `bootstrap_session` falla explícitamente con un
   `SessionBootstrapError` claro si falta, en vez de un `KeyError` — pero
   sigue siendo un bloqueante real de integración, no algo que M10 pueda
   resolver solo).
4. Reemplazar el prompt de consola de `orchestrator_recovery.
console_resolve_pause` si se quiere una interfaz de operador distinta
   (queda inyectado como parámetro de `run_game`, así que no requiere
   tocar el resto del módulo).

## Pendientes heredados sin resolver (ver `M10_SPEC.md` §13)

Placeholders numéricos sin validar contra hardware real
(`SAFE_TRAVEL_HEIGHT_MM`, `retry_backoff_s`, timeouts de M8, etc.),
ausencia de E-stop físico, y gestión de inventario de piezas de
repuesto solo como contador informativo.
