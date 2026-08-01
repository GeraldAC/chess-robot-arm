# SPEC — chess_orchestrator: Orquestador / Comunicación (M10)

> Módulo final de integración. A diferencia de M0–M9, este SPEC no describe
> un algoritmo nuevo: describe **política de producto y manejo de fallos**
> sobre contratos que ya existen y están implementados. Origen de contexto:
> `GENERAL_SPEC.md`, `M0_SPEC.md`, `M1_SPEC.md`, `M2_M3_SPEC.md`,
> `M4_M5_SPEC.md`, `M6_SPEC.md`, `M7_SPEC.md`, `M8_SPEC.md`, `M9_SPEC.md`.

## 1. Alcance

Este documento cubre el paquete Python **`chess_orchestrator`** (Host,
proceso único, mismo criterio YAGNI que el resto del proyecto):

- **`orchestrator_types.py`** (contratos internos: configuración de sesión,
  estados, excepciones)
- **`orchestrator_session.py`** (bootstrap de sesión: calibración, mapa
  articular, calibración de actuadores, conexión, orientación)
- **`orchestrator_loop.py`** (máquina de estados del ciclo de partida)
- **`orchestrator_recovery.py`** (manejo unificado de pausa/intervención
  humana)
- **`orchestrator_main.py`** (CLI de producto: partida completa contra
  hardware real o simulado)
- **`__init__.py`**

`chess_orchestrator` importa (nunca al revés) de los nueve módulos ya
implementados: `chess_calibration` (M0), `chess_vision` (M1/M2/M3),
`chess_brain` (M4/M5), `chess_planner` (M6), `chess_kinematics` (M7),
`chess_actuators` (M8), `chess_verification` (M9).

**Lo que este módulo NO hace:** no implementa visión, cinemática,
motor de ajedrez ni control de actuadores — todo eso ya existe. M10
decide **cuándo** llamar a cada uno, **en qué orden**, y **qué hacer
cuando algo falla** — las tres cosas que ningún módulo anterior podía
decidir por sí mismo porque requieren visión global del sistema.

## 2. Decisiones de producto que este SPEC resuelve

Cada módulo (M0–M9) dejó explícitamente sin resolver una o más
decisiones "de producto" y las delegó a M10 (ver tabla consolidada en
§12). Las tres estructuralmente más importantes —porque determinan la
forma de la máquina de estados— se fijan aquí:

### 2.1 Asignación de color (`robot_color`)

**Decisión: configurable por sesión**, parámetro `--robot-color {w,b}`
de `orchestrator_main.py` (default `b`: el humano abre, es el caso más
común de "robot que responde"). No se detecta ni se infiere: es un
dato de arranque, análogo a `--square-size-mm` en M0 (depende del
usuario, no tiene valor plausible por defecto salvo el que se declare
explícitamente aquí).

Consecuencia de diseño (favorable): el ciclo de turnos no necesita
casos especiales para "quién abre". La condición del loop es siempre
`board.turn == robot_color` (motor) / en caso contrario (humano) —
si `robot_color == "w"`, el primer turno ya cae naturalmente en la
rama del motor, sin necesidad de leer Visión antes de que exista una
jugada física que verificar. Ver §6.

### 2.2 Política ante fallos irrecuperables en plena partida

Afecta a `PhysicalStateMismatchError` (M9) y `TrajectoryExecutionError`
(M8). Ambos ya excluyen la corrección automática por diseño de sus
propios módulos ("M9 no corrige nada", "M8 no reintenta a ciegas") —
lo que faltaba definir es qué pasa _después_.

**Decisión: pausa indefinida con reverificación manual como camino de
recuperación, y aborto explícito como alternativa siempre disponible
— nunca aborto automático, nunca reintento silencioso.**

Justificación: `BOM.md` §4 confirma que no existe E-stop físico
independiente del Host en v1 — la pausa del Orquestador _es_ el
mecanismo de seguridad del sistema completo. Motor único de
recuperación para ambos errores (ver §9):

1. El operador corrige el problema físico manualmente (reacomoda una
   pieza, libera el brazo si quedó sujetando algo).
2. El operador ordena **"reverificar"**: M10 vuelve a llamar
   `verify_move` contra el `expected_matrix` ya calculado (el estado
   tras la jugada del motor). Si `MATCH`, la partida continúa como si
   la ejecución hubiera sido exitosa — lo que importa es el estado
   final del tablero, no si `execute_trajectory` reportó éxito interno.
3. Si sigue en `MISMATCH`, permanece pausado; el operador puede repetir
   el paso 2 tantas veces como quiera, o escoger **"abortar partida"**
   (acción explícita, nunca implícita ni por timeout).

Esto también resuelve limpiamente `UnsupportedPromotionError` (M6) y
`EngineError` (M4/5): mismo patrón de pausa, con acciones de operador
específicas por tipo (ver §9.2).

### 2.3 Lectura de Visión durante el turno humano

Este es un caso que **no cubre M9**: `verify_move` solo existe para
verificar la jugada del _robot_ (compara contra un `expected_matrix`
ya conocido). Para detectar la jugada del _humano_, M10 debe invocar
`chess_vision.process_frame` **directamente**, sin pasar por
`chess_verification`. `M2_M3_SPEC.md` señala esto explícitamente como
"responsabilidad explícita de M10, no resuelta aquí".

**Decisión: reintento acotado re-capturando (mismo patrón que
`VerificationConfig`, ver `HumanCaptureConfig` en §4.3); si se agotan
los reintentos, pausa pidiendo confirmación/ajuste humano — no aborto
automático de la partida.**

Motivo: un fallo de captura en este punto (tablero no detectado,
confianza baja) es, la mayoría de las veces, un problema transitorio
de cámara/iluminación o una pieza mal asentada — no una razón para dar
la partida por terminada. El mismo criterio se extiende a
`IllegalStateError` de `parse_vision_input` (Visión devolvió una
matriz válida pero que no corresponde a ningún movimiento legal): no
hay forma de distinguir automáticamente "Visión leyó mal" de "el
humano hizo un movimiento inválido", así que también escala a pausa
con confirmación humana, nunca a una suposición silenciosa.

> **(!) Nota sobre un gap que estaba marcado como sin confirmar:**
> `M1_SPEC_M10.md` señalaba como riesgo abierto si `verify_move` (M9)
> atrapaba `VisionError` genérico (fallo de red de la ESP32-CAM) o solo
> sus subtipos (`BoardNotFoundError`/`LowConfidenceDetectionError`). El
> SPEC completo de M9 (§2.2, §4.2) confirma que **sí** lo cubre:
> `VerificationCaptureError` explícitamente incluye "un `VisionError`
> persistente al obtener el frame (p. ej. fallo de conexión con la
> ESP32-CAM)". Ese gap queda **cerrado documentalmente** (a confirmar
> igual contra el código real antes de integrar, pero ya no es un
> pendiente de diseño). Para el camino del turno humano (que no pasa
> por `verify_move`), M10 debe replicar el mismo criterio: atrapar
> `VisionError` de forma amplia alrededor de `frame_provider()` y
> `process_frame()`, no solo los subtipos — ver `_capture_with_retry`
> en §7.1.

### 2.4 Otras decisiones menores (criterio por defecto, no bloqueantes)

| Pendiente                                                                     | Origen      | Decisión de M10                                                                                                                                                                                     |
| ----------------------------------------------------------------------------- | ----------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `CalibrationSessionNotFoundError` / `JointMapSessionNotFoundError` al iniciar | M0 / M7     | **Fail-fast**: bloquea el arranque, exige ejecutar `calibration_main.py` / construir el `JointMap` manualmente. No hay auto-disparo en v1 (evita ocultar que el tablero pudo moverse; ver §6).      |
| `UnsupportedPromotionError` (subpromoción T/A/C)                              | M6          | Pausa (misma máquina de §2.2/§9): no existe pieza física de repuesto para subpromoción en v1.                                                                                                       |
| Inventario de damas de repuesto (`SPARE_*`)                                   | M6 / BOM §5 | Solo contador informativo en `SessionContext` (decrementa al usarse); reposición física es manual, fuera de software.                                                                               |
| Desconexión WiFi prolongada de la ESP32-CAM                                   | M1          | Cubierta por el mismo mecanismo de reintento+pausa de §2.3/§7.1 (no hay política especial adicional en v1).                                                                                         |
| Reinicio del Arduino al abrir el puerto Serial (riesgo M8 §6)                 | M8 / BOM §4 | M10 conecta el actuador **una sola vez al inicio de sesión** (no reconecta entre jugadas) y lo declara explícitamente en el CLI antes de cualquier movimiento, para minimizar la ventana de riesgo. |

## 3. Pose de verificación / "home" (precondición bloqueante de M9)

`verify_move` (M9) **asume** que el brazo está en una pose que no
oculta ni ensombrece el tablero al capturar — ningún módulo existente
lo garantiza hoy. Esto es, en rigor, una decisión de **ingeniería**
(no de producto), así que la resuelvo aquí en vez de preguntarla:

**Propuesta: una ubicación fija adicional, `HOME`, medida y resuelta
por el mismo pipeline que las 68 existentes** (M0 la mide como un
punto más en el protocolo manual; M7 la resuelve como una `Location`
más al construir el `JointMap`). El Orquestador:

- envía el brazo a `HOME` al finalizar el bootstrap de sesión (pose de
  espera inicial),
- envía el brazo a `HOME` **después de cada `execute_trajectory`
  exitoso**, antes de invocar `verify_move` (despeja la cámara),
- envía el brazo a `HOME` al finalizar la partida (parking).

Esto **requiere un cambio menor, coordinado con M0 y M7**: ambos
validan hoy que el mapa tenga exactamente `68` claves
(`CalibrationSessionNotFoundError`/`JointMapSessionNotFoundError` si
no); pasar a `69` es un cambio de una constante en cada validación, no
un cambio de contrato (`CalibrationMap`/`JointMap` ya son `dict`
genéricos por `Location`). Se documenta como requisito de integración,
no como algo que M10 pueda resolver unilateralmente.

**Alternativa descartada (documentada por transparencia):** calcular
`HOME` como una configuración articular fija hardcodeada, sin pasar por
calibración/IK medidas. Es más rápida de implementar (cero cambios en
M0/M7) pero pierde la validación automática de alcanzabilidad y de no
colisión que ya da `build_joint_map`, y su seguridad para despejar la
cámara en _cualquier_ geometría de tablero real quedaría sin verificar
— no se recomienda salvo como parche temporal de prototipado.

## 4. Contratos de datos internos de M10

### 4.1 Configuración de sesión

```python
@dataclass(frozen=True)
class SessionConfig:
    # Identidad de la partida
    robot_color: Literal["w", "b"]              # ver §2.1, sin default

    # Rutas de sesión (persistencia, análogas a M0/M7)
    calibration_session_path: str
    joint_map_session_path: str
    actuator_calibration_path: str               # propiedad de hardware (M8), no de sesión

    # Visión
    esp32_cam_url: str
    piece_model_path: str

    # Motor
    stockfish_path: str
    think_time_s: float = 1.0

    # Actuadores
    serial_port: str | None = None               # None -> SimulatedActuatorDriver
    actuator_config: ActuatorConfig = ActuatorConfig()

    # Verificación (M9) y captura de turno humano (M10, ver §4.3)
    verification_config: VerificationConfig = VerificationConfig()
    human_capture_config: HumanCaptureConfig = HumanCaptureConfig()

    # Geometría (pasa a M0 si se dispara calibración; ver §6)
    expected_square_size_mm: float | None = None
```

### 4.2 Estados de la máquina

```python
class OrchestratorStatus(str, Enum):
    BOOTSTRAPPING = "BOOTSTRAPPING"
    WAITING_HUMAN_MOVE = "WAITING_HUMAN_MOVE"
    READING_HUMAN_MOVE = "READING_HUMAN_MOVE"
    ENGINE_THINKING = "ENGINE_THINKING"
    PLANNING_ROBOT_MOVE = "PLANNING_ROBOT_MOVE"
    EXECUTING_ROBOT_MOVE = "EXECUTING_ROBOT_MOVE"
    VERIFYING_ROBOT_MOVE = "VERIFYING_ROBOT_MOVE"
    PAUSED_INTERVENTION = "PAUSED_INTERVENTION"
    GAME_OVER = "GAME_OVER"
    ABORTED = "ABORTED"
```

```mermaid
stateDiagram-v2
    [*] --> BOOTSTRAPPING
    BOOTSTRAPPING --> WAITING_HUMAN_MOVE: robot_color == humano abre
    BOOTSTRAPPING --> ENGINE_THINKING: robot_color == robot abre
    BOOTSTRAPPING --> ABORTED: fallo de setup (fail-fast, ver §6)

    WAITING_HUMAN_MOVE --> READING_HUMAN_MOVE
    READING_HUMAN_MOVE --> ENGINE_THINKING: jugada humana válida
    READING_HUMAN_MOVE --> PAUSED_INTERVENTION: captura/estado ilegal (§2.3)

    ENGINE_THINKING --> PLANNING_ROBOT_MOVE: MoveResult del motor
    ENGINE_THINKING --> PAUSED_INTERVENTION: EngineError
    ENGINE_THINKING --> GAME_OVER: jaque mate / tablas (turno humano)

    PLANNING_ROBOT_MOVE --> EXECUTING_ROBOT_MOVE
    PLANNING_ROBOT_MOVE --> PAUSED_INTERVENTION: UnsupportedPromotionError

    EXECUTING_ROBOT_MOVE --> VERIFYING_ROBOT_MOVE
    EXECUTING_ROBOT_MOVE --> PAUSED_INTERVENTION: TrajectoryExecutionError

    VERIFYING_ROBOT_MOVE --> WAITING_HUMAN_MOVE: MATCH
    VERIFYING_ROBOT_MOVE --> GAME_OVER: MATCH + jaque mate / tablas
    VERIFYING_ROBOT_MOVE --> PAUSED_INTERVENTION: VerificationCaptureError / PhysicalStateMismatchError

    PAUSED_INTERVENTION --> VERIFYING_ROBOT_MOVE: operador ordena "reverificar" (§9)
    PAUSED_INTERVENTION --> READING_HUMAN_MOVE: operador ordena "reintentar lectura" (§9)
    PAUSED_INTERVENTION --> ENGINE_THINKING: operador ordena "reintentar motor" (§9)
    PAUSED_INTERVENTION --> ABORTED: operador ordena "abortar" (siempre disponible)

    GAME_OVER --> [*]
    ABORTED --> [*]
```

### 4.3 Configuración de captura en turno humano

```python
@dataclass(frozen=True)
class HumanCaptureConfig:
    """Análogo a los campos de captura de VerificationConfig (M9), pero
    sin max_mismatch_retries: no hay un 'estado esperado' contra el cual
    comparar la jugada del humano, así que ese concepto no aplica aquí."""
    max_capture_retries: int = 3
    retry_backoff_s: float = 0.5
    confidence_threshold: float = 0.5
```

### 4.4 Pausa / intervención humana

```python
class PauseReason(str, Enum):
    ENGINE_FAILURE = "ENGINE_FAILURE"                    # EngineError (M4/5)
    UNSUPPORTED_PROMOTION = "UNSUPPORTED_PROMOTION"       # UnsupportedPromotionError (M6)
    TRAJECTORY_FAILURE = "TRAJECTORY_FAILURE"             # TrajectoryExecutionError (M8)
    PHYSICAL_MISMATCH = "PHYSICAL_MISMATCH"               # PhysicalStateMismatchError (M9)
    VERIFICATION_CAPTURE_FAILURE = "VERIFICATION_CAPTURE_FAILURE"  # VerificationCaptureError (M9)
    HUMAN_CAPTURE_FAILURE = "HUMAN_CAPTURE_FAILURE"       # VisionError agotado (turno humano)
    ILLEGAL_HUMAN_STATE = "ILLEGAL_HUMAN_STATE"           # IllegalStateError (M4/5, turno humano)

@dataclass(frozen=True)
class PauseContext:
    """Contrato que orchestrator_recovery.py expone hacia la interfaz de
    operador (CLI en v1, ver §10)."""
    reason: PauseReason
    message: str
    diagnostic: VerificationResult | ExecutionReport | VisionInput | None
    available_actions: tuple[str, ...]   # subconjunto de RECOVERY_ACTIONS (§9.2)

class OrchestratorError(Exception):
    """Clase base de errores de contrato de chess_orchestrator."""

class SessionBootstrapError(OrchestratorError):
    """Fallo durante §6 (bootstrap de sesión), antes de que exista una
    partida en curso. No es recuperable dentro del mismo proceso —
    requiere intervención externa y reinicio de orchestrator_main.py."""
```

## 5. Contexto de sesión (vive durante todo el ciclo de partida)

```python
@dataclass
class SessionContext:
    """Todo lo que el loop necesita entre turnos. Mutable (a diferencia
    de los dataclasses frozen del resto del proyecto) porque representa
    el estado vivo de una partida, no un contrato de datos entre módulos."""
    config: SessionConfig
    board: chess.Board
    orientation: Orientation
    joint_map: JointMap
    actuator_calibration: ActuatorCalibration
    driver: ActuatorDriver
    engine: SimpleEngine
    status: OrchestratorStatus
    spare_queens_remaining: dict[Literal["w", "b"], int]   # inventario informativo, ver §2.4
    pause: PauseContext | None = None
```

## 6. Bootstrap de sesión (una única vez, antes del ciclo de partida)

Orden estricto (cada paso depende del anterior; fallo en cualquiera →
`SessionBootstrapError`, fail-fast, no hay recuperación automática
porque todavía no hay partida que preservar):

1. **Calibración (M0):** `load_calibration_session(path)`. Si
   `CalibrationSessionNotFoundError` → abortar arranque con mensaje
   explícito ("ejecutar `uv run chess-calibration --input <yaml>
--square-size-mm <N> --output <path>`"). **No se auto-dispara.**
2. **Mapa articular (M7):** intentar `load_joint_map_session(path)`;
   si `JointMapSessionNotFoundError`, llamar `build_joint_map(
calibration_map)` (orden de minutos, aceptable como paso de
   preparación) y `save_joint_map_session`. `UnreachableLocationError`
   aquí es fatal para el arranque (geometría medida en M0 no es viable
   para el brazo real — requiere recalibrar, no es un error de
   partida).
3. **Calibración de actuadores (M8):** `load_actuator_calibration(
actuator_calibration_path)`. `ActuatorCalibrationNotFoundError` →
   abortar (procedimiento de calibración física de servos, fuera de
   alcance de software).
4. **Conexión del brazo (M8):** instanciar `SerialActuatorDriver` (o
   `SimulatedActuatorDriver` si `serial_port is None`) y conectar.
   `ActuatorConnectionError` → abortar. Se conecta **una sola vez**
   aquí (ver §2.4, riesgo de reinicio del Arduino por DTR).
5. **Orientación (M2/3):** con el tablero en posición inicial
   (responsabilidad del operador, el software no puede verificarlo),
   `calibrate_orientation(frame, piece_model)`. `OrientationAmbiguousError`
   → abortar con mensaje pidiendo confirmar posición inicial estándar.
6. **Motor (M4/5):** `init_engine(stockfish_path)`. `EngineError` →
   abortar.
7. **Pose inicial:** enviar el brazo a `HOME` (§3).
8. Crear `SessionContext` con `board = chess.Board()` (partida nueva —
   ver nota de alcance en §11) y `status` inicial según §2.1.

## 7. Ciclo por turno humano

### 7.1 Captura con reintento (resuelve §2.3)

```python
def _capture_with_retry(
    ctx: SessionContext, side_to_move: Literal["w", "b"],
) -> VisionInput:
    """Reintenta hasta config.human_capture_config.max_capture_retries,
    atrapando VisionError de forma AMPLIA (no solo BoardNotFoundError /
    LowConfidenceDetectionError) alrededor tanto de fetch_frame como de
    process_frame — mismo criterio que M9 aplica internamente para
    frame_provider() (ver nota de §2.3). Si se agotan los reintentos,
    propaga la última excepción; el llamador la traduce a PauseContext
    (HUMAN_CAPTURE_FAILURE)."""
```

### 7.2 Flujo

1. `vision_input = _capture_with_retry(ctx, side_to_move=humano)`.
   Fallo agotado → `PauseContext(HUMAN_CAPTURE_FAILURE, ...)`,
   acciones disponibles: `reintentar_lectura`, `abortar`.
2. `board_before = ctx.board.copy()`.
3. `move = parse_vision_input(vision_input, ctx.board)` (muta
   `ctx.board`). `IllegalStateError` → `PauseContext(
ILLEGAL_HUMAN_STATE, ...)`, acciones: `reintentar_lectura`,
   `abortar`. **No se asume automáticamente que el humano jugó mal**
   ni que Visión leyó mal — se le pide al operador confirmar.
4. `move_result = build_move_result(ctx.board, move, board_before)`.
5. Si `move_result.game_status` en `{checkmate, stalemate, draw}` →
   `GAME_OVER`.
6. En otro caso, `status = ENGINE_THINKING`.

No hay ejecución física en este turno (el humano ya movió la pieza con
su propia mano — ver `M6_SPEC.md` §1).

## 8. Ciclo por turno del motor

1. `board_before = ctx.board.copy()`.
2. `move = get_best_move(ctx.board, ctx.engine, think_time_s)`.
   `EngineError` → `PauseContext(ENGINE_FAILURE, ...)`, acciones:
   `reintentar_motor`, `abortar`.
3. `ctx.board.push(move)` (M10 aplica la jugada explícitamente — a
   diferencia de `parse_vision_input`, `get_best_move` no muta el
   tablero, ver `M4_M5_SPEC.md` §3).
4. `move_result = build_move_result(ctx.board, move, board_before)`.
5. `physical_plan = plan_move(move_result, board_before)`.
   `UnsupportedPromotionError` → `PauseContext(
UNSUPPORTED_PROMOTION, ...)`, acciones: `abortar` únicamente (no
   hay pieza física de repuesto que "reintentar").
6. `trajectory = plan_trajectory(physical_plan, ctx.joint_map)`.
7. `execution_report = execute_trajectory(trajectory, ctx.driver,
ctx.actuator_calibration, ctx.config.actuator_config)`.
   `TrajectoryExecutionError` → `PauseContext(TRAJECTORY_FAILURE,
diagnostic=exc.partial_report, ...)`, acciones: `reverificar`,
   `abortar` (ver §9.1 — el brazo queda congelado, no se reintenta la
   trayectoria).
8. Enviar el brazo a `HOME` (§3) — despeja la cámara.
9. `verification_result = verify_move(matrix_from(move_result.
resulting_fen), frame_provider, piece_model, ctx.orientation,
side_to_move=humano, ctx.config.verification_config)`.
   - `VerificationCaptureError` → `PauseContext(
VERIFICATION_CAPTURE_FAILURE, ...)`, acciones: `reverificar`,
     `abortar`.
   - `PhysicalStateMismatchError` → `PauseContext(PHYSICAL_MISMATCH,
diagnostic=exc.result, ...)`, acciones: `reverificar`, `abortar`.
10. Si `MATCH`: si `move_result.game_status` indica fin de partida →
    `GAME_OVER`; si no, `status = WAITING_HUMAN_MOVE`.

## 9. Manejo unificado de pausa/intervención (`orchestrator_recovery.py`)

### 9.1 Principio

Ningún error de partida se resuelve solo ni se descarta. Todo error no
capturado más arriba en la pila (Visión, motor, planificación,
actuación, verificación) transiciona a `PAUSED_INTERVENTION` con un
`PauseContext` que expone: qué falló, el diagnóstico disponible
(`VerificationResult.mismatches`, `ExecutionReport.failed_at_index`,
etc.) y qué acciones puede tomar el operador. El Orquestador nunca
decide por sí mismo cuál de las acciones ejecutar.

### 9.2 Acciones de recuperación por motivo

| `PauseReason`                  | Acciones disponibles            | Efecto de cada acción                                                                    |
| ------------------------------ | ------------------------------- | ---------------------------------------------------------------------------------------- |
| `ENGINE_FAILURE`               | `reintentar_motor`, `abortar`   | Reintenta `get_best_move` (posible reinicio de `SimpleEngine` si el proceso murió).      |
| `UNSUPPORTED_PROMOTION`        | `abortar`                       | Sin alternativa: no hay pieza física de repuesto para T/A/C en v1.                       |
| `TRAJECTORY_FAILURE`           | `reverificar`, `abortar`        | El operador corrige a mano; `reverificar` llama `verify_move` contra el estado esperado. |
| `PHYSICAL_MISMATCH`            | `reverificar`, `abortar`        | Igual que arriba — mismo mecanismo, distinto origen.                                     |
| `VERIFICATION_CAPTURE_FAILURE` | `reverificar`, `abortar`        | Reintenta la captura (posible problema de cámara/WiFi ya transitorio).                   |
| `HUMAN_CAPTURE_FAILURE`        | `reintentar_lectura`, `abortar` | Vuelve a `_capture_with_retry` para el turno humano.                                     |
| `ILLEGAL_HUMAN_STATE`          | `reintentar_lectura`, `abortar` | Igual — cubre tanto misread de Visión como jugada humana realmente inválida.             |

`abortar` está **siempre disponible** y es la única acción que no
requiere que el operador haya hecho nada físicamente antes de
invocarla.

### 9.3 Interfaz de operador (v1)

En v1 (`orchestrator_main.py`), la resolución de `PAUSED_INTERVENTION`
es un prompt de consola bloqueante: imprime `PauseContext.message` +
diagnóstico + `available_actions`, y espera la selección del operador
antes de continuar el loop. Una interfaz gráfica queda fuera de
alcance de este SPEC (ver §13).

## 10. CLI (`orchestrator_main.py`)

```powershell
uv run chess-orchestrator --robot-color {w,b} `
  --esp32-cam-url <url> --model <pt> --stockfish-path <path> `
  --calibration-session <json> --joint-map-session <json> `
  --actuator-calibration <yaml> [--serial-port COM3 | --simulate] `
  [--think-time 1.0] [--square-size-mm <N>]
```

| Argumento                | Requerido | Default | Descripción                                                        |
| ------------------------ | --------- | ------- | ------------------------------------------------------------------ |
| `--robot-color`          | Sí        | —       | `w` o `b` (ver §2.1)                                               |
| `--esp32-cam-url`        | Sí        | —       | IP estática de la ESP32-CAM (ver `M1_SPEC_M10.md`)                 |
| `--model`                | Sí        | —       | Ruta al modelo de piezas                                           |
| `--stockfish-path`       | Sí        | —       | Ruta al binario de Stockfish                                       |
| `--calibration-session`  | Sí        | —       | Ruta al `CalibrationMap` de sesión (M0)                            |
| `--joint-map-session`    | No        | —       | Si se omite o no existe, se construye en el bootstrap (§6, paso 2) |
| `--actuator-calibration` | Sí        | —       | Calibración de servos, propiedad de hardware (M8)                  |
| `--serial-port`          | No        | —       | Puerto del Arduino; mutuamente excluyente con `--simulate`         |
| `--simulate`             | No        | `false` | Usa `SimulatedActuatorDriver` en vez de hardware real              |
| `--think-time`           | No        | `1.0`   | Segundos de cómputo de Stockfish por jugada                        |

Código de salida: `0` si `GAME_OVER` (partida terminada normalmente),
`1` si `ABORTED` (por operador o por `SessionBootstrapError`).

## 11. Alcance y supuestos explícitos de v1

- **Una sesión de proceso = una partida completa.** No se soporta
  reanudar una partida a medio camino tras un reinicio completo del
  proceso `orchestrator_main.py` (solo se soporta pausa _dentro_ del
  mismo proceso vivo, vía §9). Es coherente con que M0/M7 tratan la
  calibración y el mapa articular como artefactos de sesión, no de
  partida persistente entre reinicios.
- El tablero debe estar en posición inicial estándar al arrancar el
  bootstrap (§6, paso 5) — no se valida por software más allá de lo
  que ya hace `calibrate_orientation`.
- No hay reconexión del actuador entre jugadas (§2.4) — si la conexión
  Serial se cae a mitad de partida, es un `TrajectoryExecutionError`/
  `ActuatorConnectionError` que escala a pausa, no a reconexión
  automática (reconectar reinicia el Arduino y podría soltar una
  pieza sostenida).

## 12. Errores de flujo consolidados (todos los orígenes)

| Excepción                                                            | Origen  | Cuándo (fase)                          | `PauseReason` / manejo                                 |
| -------------------------------------------------------------------- | ------- | -------------------------------------- | ------------------------------------------------------ |
| `CalibrationSessionNotFoundError`                                    | M0      | Bootstrap                              | `SessionBootstrapError` (fail-fast)                    |
| `UnreachableLocationError`                                           | M7      | Bootstrap (construcción de `JointMap`) | `SessionBootstrapError` (fail-fast)                    |
| `JointMapSessionNotFoundError`                                       | M7      | Bootstrap                              | Reconstruye `JointMap` (no es fatal, §6)               |
| `ActuatorCalibrationNotFoundError`                                   | M8      | Bootstrap                              | `SessionBootstrapError` (fail-fast)                    |
| `ActuatorConnectionError`                                            | M8      | Bootstrap                              | `SessionBootstrapError` (fail-fast)                    |
| `OrientationAmbiguousError`                                          | M2/3    | Bootstrap                              | `SessionBootstrapError` (fail-fast)                    |
| `EngineError`                                                        | M4/5    | Bootstrap o turno del motor            | Fatal en bootstrap; `ENGINE_FAILURE` en partida        |
| `VisionError` / `BoardNotFoundError` / `LowConfidenceDetectionError` | M1/M2/3 | Turno humano (lectura directa)         | `HUMAN_CAPTURE_FAILURE` (tras agotar reintentos, §7.1) |
| `IllegalStateError`                                                  | M4/5    | Turno humano                           | `ILLEGAL_HUMAN_STATE`                                  |
| `UnsupportedPromotionError`                                          | M6      | Turno del motor                        | `UNSUPPORTED_PROMOTION`                                |
| `TrajectoryExecutionError`                                           | M8      | Turno del motor (ejecución)            | `TRAJECTORY_FAILURE`                                   |
| `VerificationCaptureError`                                           | M9      | Turno del motor (verificación)         | `VERIFICATION_CAPTURE_FAILURE`                         |
| `PhysicalStateMismatchError`                                         | M9      | Turno del motor (verificación)         | `PHYSICAL_MISMATCH`                                    |

## 13. Pendientes que M10 hereda sin resolver (fuera de alcance de v1)

- Todos los placeholders numéricos sin validar contra hardware real:
  `SAFE_TRAVEL_HEIGHT_MM`, `POSITION_TOLERANCE_MM` (M7),
  `max_joint_speed_deg_s`/`gripper_settle_s`/`first_move_settle_s` (M8),
  `retry_backoff_s`/`confidence_threshold` (M9) — M10 los expone como
  configuración pero no los valida.
- Interfaz de operador más allá de un prompt de consola (§9.3) — una
  UI gráfica para `PauseContext` es mejora futura, no v1.
- Cambio coordinado en M0/M7 para la ubicación `HOME` (§3) — de
  producto/ingeniería, pendiente de implementar en esos módulos, no
  solo de diseñar aquí.
- Gestión activa de inventario de piezas de repuesto (hoy solo
  contador informativo, sin bloquear ni alertar reposición, §2.4).
- Sin E-stop físico independiente del Host (`BOM.md` §4) — mitigado
  por diseño (pausa como único mecanismo de seguridad), no eliminado.

## 14. Estructura de proyecto

```text
chess-robot-arm/
├── src/
│   ├── chess_brain/            # M4-5
│   ├── chess_vision/            # M1(recepción)+M2-3
│   ├── chess_planner/           # M6
│   ├── chess_calibration/       # M0
│   ├── chess_kinematics/        # M7
│   ├── chess_actuators/         # M8
│   ├── chess_verification/      # M9
│   └── chess_orchestrator/      # M10 (a implementar)
│       ├── __init__.py
│       ├── M10_SPEC.md
│       ├── orchestrator_types.py       # SessionConfig, estados, PauseContext, excepciones
│       ├── orchestrator_session.py     # bootstrap_session (§6)
│       ├── orchestrator_loop.py        # play_turn_human, play_turn_engine (§7, §8)
│       ├── orchestrator_recovery.py    # manejo de PAUSED_INTERVENTION (§9)
│       └── orchestrator_main.py        # CLI de producto
├── firmware/
└── tests/
```
