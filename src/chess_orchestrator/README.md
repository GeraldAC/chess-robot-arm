# chess_orchestrator (M10) — cómo integrarlo en el repo real

Este paquete se desarrolló y testeó **de forma aislada** (sin el resto
del repo `chess-robot-arm` instalado), usando fakes basados en los
contratos documentados en los `*_SPEC_M10.md`. 22/22 tests pasan contra
esos fakes — validan la lógica de orquestación (máquina de estados,
reintentos, manejo de errores), **no** la integración real con M0-M9.

## 1. Ubicación

Copiar tal cual dentro de la estructura ya existente (`GENERAL_SPEC.md` §9):

```plaintext
chess-robot-arm/
├── src/
│   ├── chess_orchestrator/   ← este paquete
│   ├── chess_brain/
│   ├── chess_vision/
│   ├── chess_planner/
│   ├── chess_calibration/
│   ├── chess_kinematics/
│   ├── chess_actuators/
│   └── chess_verification/
└── tests/
    ├── chess_orchestrator/   ← mover aquí test_*.py + conftest.py
    ...
```

## 2. Dependencias nuevas

- `python-chess` (import `chess`) — ya es dependencia transitiva de
  `chess_brain` según M4_M5_SPEC_M10.md, pero `chess_orchestrator` la
  usa directamente (`chess.Board()`, `board.push()`, `board.copy()`).
- `pyyaml` — solo para `cli.py` (parseo de `M10Config` desde YAML).
- `ultralytics` — asumido para cargar `piece_model` en
  `ports.default_ports()` (ver nota ADAPTAR ahí mismo, no confirmado
  contra el código real de `chess_vision`).

## 3. Qué hay que confirmar/ajustar antes de integrar (ver `shims.py`)

`chess_orchestrator/shims.py` centraliza **todos** los imports hacia
M0-M9 que no se pudieron confirmar contra código real en este entorno.
Cada uno tiene un fallback de desarrollo que **nunca** debe ejecutarse
en producción — si algo cae en el fallback al correr contra el repo
real, es señal de que el path de import está mal.

Lista de imports a confirmar (todos con comentario `⚠️`/`ADAPTAR` en el
código):

- `chess_calibration.ArmPoint`, `chess_calibration.CalibrationSessionNotFoundError`
- `chess_vision.vision_types.VisionError`, `.OrientationAmbiguousError`
- `chess_brain.EngineError`, `.IllegalStateError`
- `chess_planner.UnsupportedPromotionError`
- `chess_kinematics.UnreachableLocationError`, `.JointMapSessionNotFoundError`,
  `.ArmWaypoint`, `.GripperAction`, `.WaypointKind`
- `chess_actuators.TrajectoryExecutionError`, `.ActuatorConfig`
- `chess_verification.VerificationCaptureError`, `.PhysicalStateMismatchError`,
  `.VerificationConfig`

Además, dos riesgos de diseño explícitos (ya documentados en
`M10_SPEC.md` §3 y §10):

1. **`home_pose.inject_home_pose`** agrega una clave sintética
   `"HOME_POSE"` a `calibration_map` antes de `build_joint_map`. Hay
   que confirmar que M0/M7 no validan/rechazan claves fuera del
   conjunto fijo de 68. Si lo hacen, hay que calcular un `JointMap`
   paralelo para `HOME_POSE` (fuera de `build_joint_map` estándar).
2. **`session._validate_home_pose_empirically`** es una validación
   mínima (confirmación visual humana). No reemplaza probar con
   hardware real que `HOME_POSE` efectivamente no ocluye el tablero.

## 4. Cómo correr los tests

```bash
cd chess-robot-arm
PYTHONPATH=src python -m pytest tests/chess_orchestrator -v
```

Los tests usan exclusivamente los fakes de `conftest.py` — no requieren
Stockfish, Arduino, ni ESP32-CAM conectados.

## 5. Uso (una vez integrado y confirmado lo del punto 3)

```bash
uv run chess-orchestrator --config config.yaml
```

`config.yaml` debe tener, como mínimo, las claves obligatorias de
`M10Config` (`robot_color`, `esp32_cam_url`, `serial_port`,
`stockfish_path`) — el resto tiene defaults documentados en
`config.py` / `M10_SPEC.md` §7.
