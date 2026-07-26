# SPEC — chess_verification: Verificación Post-Movimiento (M9)

> **Estado: implementado, 13/13 tests pasando.** Depende de tres
> decisiones de producto tomadas explícitamente para este SPEC (ver §2):
> (1) el alcance de la verificación es **el tablero de 64 casillas únicamente**,
> no las zonas de descarte/repuesto de `chess_planner` (M6); (2) el manejo de discrepancias distingue
> **dos tipos de fallo** (falla de captura de Visión vs. discrepancia de
> estado real) con políticas de reintento independientes, escalando siempre
> mediante una excepción explícita — sin intento de autocorrección; (3) M9
> depende de una **precondición aún no garantizada por ningún módulo
> implementado**: que el brazo esté en una pose que no ocluya ni ensombrezca
> el tablero al momento de capturar. Este tercer punto sigue siendo un pendiente cruzado bloqueante
> (§7) que toca a `chess_planner`/`chess_kinematics` (M6/M7), no a este
> módulo — la implementación de `chess_verification` lo asume como
> precondición externa, no lo resuelve.

## 1. Alcance

Este documento cubre el paquete Python **`chess_verification`** (Host,
importado por el Orquestador — mismo proceso, mismo criterio YAGNI que el
resto del proyecto):

- **`verification_types.py`** (contratos internos, excepciones, `VerificationResult`)
- **`verification_core.py`** (`verify_move`, `diff_matrices`)
- **`verification_main.py`** (CLI de producto: verificación end-to-end sobre una imagen local, sin depender del brazo real)
- **`__init__.py`**

`chess_verification` depende de:

- **`chess_vision`** (`process_frame`, `BoardNotFoundError`,
  `LowConfidenceDetectionError`, `VisionInput`, `Orientation`) — de ahí
  viene la lectura real del tablero.
- **`chess_brain`** (`BoardMatrix`, `matrices_equal`) — de ahí viene la
  noción de "estado esperado" y la comparación estricta ya existente; M9
  no reimplementa esta lógica, la reutiliza.

**Lo que este módulo NO hace:** M9 no decide la jugada (M4/M5), no
planifica ni ejecuta movimiento físico (M6/M7/M8), y **no mueve el
brazo** — ni siquiera a una posición de "retirada" para despejar la
cámara (ver §2.3). Tampoco intenta corregir una discrepancia detectada:
solo la reporta como señal de flujo explícita hacia el Orquestador (M10),
mismo patrón que `TrajectoryExecutionError` (M8) o `IllegalStateError`
(M4).

## 2. Enfoque técnico

### 2.1 Alcance de la verificación: solo el tablero de 64 casillas

**Decisión: v1 verifica únicamente las 64 casillas del tablero, no las
zonas `DISCARD_WHITE/BLACK` ni `SPARE_WHITE/BLACK` de `chess_planner`
(M6).**

Motivo, revisando lo ya implementado en M2/M3 y M0:

- `chess_vision.board_detector.compute_square_grid` construye la grilla
  de detección **a partir del contorno del tablero** (M2). Las zonas
  están físicamente fuera de ese contorno (`M0_SPEC.md` §7 las ubica en
  los flancos laterales del tablero) — no forman parte de la
  `CameraOrientedGrid` de 8x8 y no hay ningún mecanismo hoy que las
  traduzca a una posición verificable.
- `chess_vision.square_mapper.assign_pieces_to_grid` solo asigna una
  detección a una casilla si su ancla (bottom-center) cae dentro del
  polígono de alguna de las 64 casillas (point-in-polygon). Una pieza
  detectada en una bandeja de descarte, si la cámara la ve, **hoy se
  descarta silenciosamente** — este comportamiento ya está señalado como
  pendiente sin resolver en `M2_M3_SPEC.md` §12 ("Manejo de piezas
  capturadas que queden dentro del encuadre pero fuera del área de las
  64 casillas").
- No hay ninguna confirmación de que el FOV de la ESP32-CAM (pensado
  para el tablero, `BOM.md` §2) efectivamente cubra las zonas físicas
  definidas en `M0_SPEC.md` §7 — es una asunción de hardware no
  validada.

Extender la verificación a las zonas requeriría primero resolver ese
pendiente de M2/M3 (detectar y mapear piezas fuera del polígono del
tablero) y confirmar el encuadre físico de la cámara — trabajo que no
corresponde a este SPEC. Se documenta como mejora futura en §7, no como
alcance de v1.

**Consecuencia práctica:** M9 puede confirmar que una jugada normal,
captura, enroque o en passant terminó con el tablero en el estado
correcto, pero **no puede confirmar** que una pieza capturada realmente
cayó en su bandeja, ni que la Dama de repuesto usada en una promoción
salió correctamente de `SPARE_WHITE/BLACK`. Esta limitación debe ser
explícita para el Orquestador (M10), no implícita.

### 2.2 Manejo de discrepancias: dos tipos de fallo, con reintentos independientes

`chess_vision.process_frame` ya puede fallar por razones que no son una
discrepancia de estado: `BoardNotFoundError` (el tablero no se detectó
en el frame) o `LowConfidenceDetectionError` (una o más casillas por
debajo del umbral de negocio). Estas son fallas **de captura**, y son
justamente el tipo de problema transitorio que `M2_M3_SPEC.md` §12 ya
anticipó ("iluminación variable, sombra proyectada por el brazo") sin
resolver su política de reintento — se dejó explícitamente para quien
consuma Visión. M9 es ese consumidor para el caso post-movimiento, así
que le corresponde definirla:

- **Falla de captura** (`BoardNotFoundError` /
  `LowConfidenceDetectionError`): se reintenta re-capturando un nuevo
  frame hasta `max_capture_retries` veces. Motivo: es plausible que sea
  ruido transitorio (autoenfoque, brillo momentáneo) no relacionado con
  el estado real del tablero. Se cubre explícitamente fallos de conexión
  con la ESP32-CAM (VisionError de frame_provider()), no solo
  BoardNotFoundError/LowConfidenceDetectionError de process_frame.
- **Discrepancia de estado** (Visión leyó una matriz válida, pero no
  coincide con la esperada): se reintenta re-capturando hasta
  `max_mismatch_retries` veces **antes** de declarar la discrepancia
  final. Motivo distinto al anterior: no es que Visión no pudo leer,
  sino que leyó algo distinto a lo esperado — la causa más probable de
  un falso positivo aquí es que el propio brazo todavía esté ocluyendo
  parcialmente una casilla en el frame capturado (ver §2.3), no ruido
  de sensor. Por eso se cuenta y configura por separado de
  `max_capture_retries`.

Se usan contadores **separados** (y no uno combinado) porque son modos
de falla de naturaleza distinta y conviene poder diagnosticarlos por
separado en el `VerificationResult`/logs — mismo espíritu que M8 §2.3
separó "fallo de comunicación" de "fallo físico real" en vez de
tratarlos como una sola categoría.

Si se agotan los reintentos en cualquiera de los dos casos, M9 **aborta
y escala** vía una excepción explícita (`VerificationCaptureError` o
`PhysicalStateMismatchError`, ver §3.2) — nunca intenta una corrección
automática. Motivo, igual que M8 §2.3: M9 no tiene forma de mover el
brazo ni de saber cómo "arreglar" una pieza mal colocada; intervenir a
ciegas es más riesgoso que detenerse y escalar a un humano.

### 2.3 Precondición no resuelta: pose de verificación fuera de cámara

`M7_SPEC.md` garantiza que cada `ArmWaypoint` de tipo `TRANSIT` respeta
`SAFE_TRAVEL_HEIGHT_MM` para **evitar colisiones**, no para **despejar el
campo de visión de la cámara**. Nada en M6/M7/M8, tal como están
implementados hoy, garantiza que el brazo termine una `ArmTrajectory`
fuera del encuadre de la ESP32-CAM. Si M9 captura mientras el brazo
todavía ocluye o ensombrece parte del tablero, el resultado más probable
es exactamente el modo de falla transitorio que §2.2 intenta absorber
con `max_mismatch_retries` — pero eso solo mitiga el síntoma, no lo
resuelve de raíz.

**Este SPEC no puede resolver ese punto por sí solo**, porque implica
mover el brazo (responsabilidad de M6/M7/M8, no de M9). Se documenta
como **precondición explícita del contrato**: `verify_move` (§4) asume
que quien lo invoca (el Orquestador, M10) ya garantizó que el brazo está
en una posición de "verificación" adecuada. Ver §7 para el pendiente
cruzado que esto genera sobre M6/M7/M8.

## 3. Contrato de datos

### 3.1 Tipos base

```python
Location = str
# Reutiliza la misma noción que el resto del proyecto, pero M9 solo
# produce/consume casillas del tablero ("a1".."h8") — no Zone (ver §2.1).

@dataclass(frozen=True)
class SquareMismatch:
    """Una discrepancia puntual entre lo esperado y lo detectado en una
    casilla."""
    square: Location            # "a1".."h8"
    expected: str | None        # código de pieza esperado, o None si se esperaba vacía
    actual: str | None          # lo reportado por Visión, o None si vacía

class VerificationStatus(str, Enum):
    MATCH = "MATCH"
    MISMATCH = "MISMATCH"

@dataclass(frozen=True)
class VerificationResult:
    """Contrato de salida M9 -> M10. Resume la comparación entre el
    estado esperado (chess_brain, tras aplicar la jugada del robot) y el
    estado real reportado por Visión tras la ejecución física."""
    status: VerificationStatus
    mismatches: list[SquareMismatch]   # vacío si status == MATCH
    capture_attempts: int              # intentos de process_frame consumidos (incluye reintentos por falla de captura)
    mismatch_attempts: int             # recapturas consumidas por discrepancia de estado (0 si coincidió al primer intento válido)
    vision_input: VisionInput          # última lectura usada, para logging/depuración de M10

@dataclass(frozen=True)
class VerificationConfig:
    """Parámetros de ejecución, expuestos como configuración en vez de
    constantes fijas — mismo patrón que ActuatorConfig (M8)."""
    max_capture_retries: int = 3     # ante BoardNotFoundError / LowConfidenceDetectionError
    max_mismatch_retries: int = 1    # recaptura ante discrepancia antes de escalar (§2.2)
    retry_backoff_s: float = 0.5     # PLACEHOLDER — sin validar contra latencia real del pipeline de Visión
    confidence_threshold: float = 0.5  # pasado tal cual a process_frame (M2-3); M9 no reimplementa el umbral de negocio
```

### 3.2 Errores

```python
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
    IllegalStateError (M4). M9 NO intenta ninguna corrección
    automática (ver §2.2)."""
    def __init__(self, result: VerificationResult):
        self.result = result
        super().__init__(
            f"{len(result.mismatches)} discrepancia(s) tras "
            f"{result.mismatch_attempts} recaptura(s)"
        )
```

## 4. Diseño interno

### 4.1 `verification_types.py`

Contiene los tipos y excepciones de §3. Sin lógica.

### 4.2 `verification_core.py`

```python
def diff_matrices(expected: BoardMatrix, actual: BoardMatrix) -> list[SquareMismatch]:
    """Compara casilla por casilla (misma convención que BoardMatrix:
    fila 0 = rank 8, col 0 = 'a') y retorna la lista de discrepancias.
    Lista vacía si son idénticas. Función pura, sin dependencia de
    Visión ni de reintentos."""

def verify_move(
    expected_matrix: BoardMatrix,
    frame_provider: Callable[[], RawFrame],
    piece_model,
    orientation: Orientation,
    side_to_move: Literal["w", "b"],
    config: VerificationConfig = VerificationConfig(),
) -> VerificationResult:
    """Punto de entrada único de chess_verification.

    PRECONDICIÓN (responsabilidad del llamador, ver §2.3): el brazo debe
    estar en una pose que no oculte ni ensombrezca el tablero.

    1. Llama frame_provider() + process_frame(...) hasta obtener una
       lectura válida, reintentando ante BoardNotFoundError /
       LowConfidenceDetectionError hasta config.max_capture_retries
       veces (backoff config.retry_backoff_s). Si se agotan, lanza
       VerificationCaptureError.
    2. Compara vision_input.board_matrix contra expected_matrix vía
       chess_brain.matrices_equal. Si coinciden, retorna
       VerificationResult(status=MATCH, mismatches=[], ...).
    3. Si no coinciden, recaptura (repite el paso 1 con un frame nuevo)
       hasta config.max_mismatch_retries veces. Si alguna recaptura
       coincide, retorna MATCH (con mismatch_attempts > 0).
    4. Si sigue sin coincidir tras agotar los reintentos, construye
       VerificationResult(status=MISMATCH, mismatches=diff_matrices(...))
       y lanza PhysicalStateMismatchError(result).

    frame_provider se recibe como callable (no como RawFrame directo)
    para: (a) permitir obtener un frame *nuevo* en cada reintento, y
    (b) desacoplar chess_verification de camera_capture.fetch_frame —
    en producción el Orquestador inyecta algo como
    functools.partial(fetch_frame, esp32_cam_url); en tests se inyecta
    una función que retorna frames de fixture.
    El reintento cubre también fallos de frame_provider(), no solo de
    process_frame.
    """
```

### 4.3 `verification_main.py` — CLI de producto

Análogo a `vision_main.py` (M2-3): toma una imagen local en vez de
depender de la ESP32-CAM real, para poder probar el flujo de
comparación sin hardware.

**Argumentos:**

| Argumento                | Requerido | Default    | Descripción                                                               |
| ------------------------ | --------- | ---------- | ------------------------------------------------------------------------- |
| `--image`                | Sí        | —          | Ruta a la imagen local a usar como lectura post-movimiento                |
| `--model`                | Sí        | —          | Ruta al modelo de piezas (`chess-model-yolov8m.pt`)                       |
| `--expected-fen`         | Sí        | —          | FEN del estado esperado (se convierte a `BoardMatrix` vía `python-chess`) |
| `--orientation`          | No        | `identity` | `identity` / `rotated_180` (misma convención que `vision_main.py`)        |
| `--side-to-move`         | No        | `w`        | `w`/`b`                                                                   |
| `--max-capture-retries`  | No        | `3`        | Ver `VerificationConfig`                                                  |
| `--max-mismatch-retries` | No        | `1`        | Ver `VerificationConfig`                                                  |
| `--confidence-threshold` | No        | `0.5`      | Ver `VerificationConfig`                                                  |

Con `--image` fijo, cada reintento reutiliza la misma imagen (no hay
recaptura real posible sin cámara) — suficiente para probar la lógica de
comparación y de conteo de intentos, no la robustez ante variación real
de iluminación entre capturas. Código de salida `0` si `MATCH`, `1` si
`PhysicalStateMismatchError`/`VerificationCaptureError`.

### 4.4 `__init__.py` — Superficie pública

```python
from chess_verification.verification_core import verify_move, diff_matrices
from chess_verification.verification_types import (
    VerificationConfig, VerificationResult, VerificationStatus, SquareMismatch,
    VerificationError, VerificationCaptureError, PhysicalStateMismatchError,
)
```

Igual que en los módulos anteriores, este es el único contrato que el
futuro Orquestador (M10) debería asumir estable.

## 5. Estructura del proyecto

```structure
chess-robot-arm/
├── src/
│   ├── chess_brain/                   # M4-5 (implementado)
│   ├── chess_vision/                  # M2-3 (implementado)
│   ├── chess_planner/                 # M6 (implementado)
│   ├── chess_calibration/             # M0 (implementado)
│   ├── chess_kinematics/              # M7 (implementado)
│   ├── chess_actuators/               # M8 (implementado)
│   └── chess_verification/            # M9 (a implementar)
│       ├── __init__.py
│       ├── M9_SPEC.md
│       ├── verification_types.py       # VerificationResult, SquareMismatch, excepciones
│       ├── verification_core.py        # verify_move, diff_matrices
│       └── verification_main.py        # CLI de producto
└── tests/
    ├── test_brain/
    ├── test_vision/
    ├── test_planner/
    ├── test_calibration/
    ├── test_kinematics/
    ├── test_actuators/
    └── test_verification/
        ├── __init__.py
        ├── test_verification_core.py
        ├── test_verification_main.py
        └── fixtures/
            ├── __init__.py
            └── sample_frames/           # puede reusar fixtures de test_vision
```

No se requieren dependencias nuevas: `chess_verification` reutiliza
`ultralytics`/`opencv-python` (indirectamente, vía `chess_vision`) y
`chess` (indirectamente, vía `chess_brain`).

## 6. Alternativas evaluadas y descartadas

| Alternativa                                                                   | Por qué se descartó para v1                                                                                                                                                                                           |
| ----------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Verificar también las zonas de descarte/repuesto en v1**                    | Requiere primero resolver el pendiente de M2/M3 (piezas fuera del polígono de las 64 casillas se descartan silenciosamente) y confirmar que el FOV de la cámara las cubre — ninguno resuelto hoy. Ver §2.1.           |
| **Un solo contador de reintentos para falla de captura + discrepancia**       | Son modos de falla de naturaleza distinta (Visión no pudo leer, vs. Visión leyó algo distinto a lo esperado); combinarlos dificulta el diagnóstico. Ver §2.2.                                                         |
| **Corrección automática ante discrepancia** (p. ej. reintentar el movimiento) | Sin feedback de posición (mismo hecho ya señalado en M0/M7/M8), M9 no puede saber si un movimiento correctivo mejoraría o empeoraría la situación. Se prefiere escalar a humano, mismo criterio que M8 §2.3/§8.       |
| **Que M9 mueva el brazo a una pose "segura para cámara" antes de capturar**   | Rompería la separación de responsabilidades del proyecto (M9 no controla el brazo, ver §1); además duplicaría lógica de trayectoria que ya es responsabilidad de M6/M7. Se deja como precondición externa (§2.3, §7). |

## 7. Pendiente (fuera de alcance de este SPEC)

- **Bloqueante, cruzado con M6/M7/M8: pose de verificación fuera de
  cámara.** Ningún módulo implementado hoy garantiza que el brazo
  termine una `ArmTrajectory` en una posición que no ocluya ni
  ensombrezca el tablero. Se recomienda resolverlo agregando un
  waypoint de "parking"/verificación al final de cada `PhysicalPlan`
  (M6) o `ArmTrajectory` (M7) — el mismo pendiente que
  `M8_SPEC.md` §9 y `GENERAL_SPEC.md` §7 ya señalan como "posición de
  home/parking al iniciar/finalizar sesión", pero que se vuelve
  bloqueante para M9 específicamente después de **cada jugada**, no
  solo al iniciar/cerrar sesión.
- **Verificación de zonas de descarte/repuesto** — fuera de alcance de
  v1 (§2.1, §6); requiere resolver primero el pendiente de M2/M3 sobre
  piezas detectadas fuera del polígono de las 64 casillas.
- **Política de M10 ante `PhysicalStateMismatchError`**: ¿pausar
  indefinidamente esperando corrección manual + reintentar
  verificación, abortar la partida, o algo intermedio? Decisión de
  producto para el Orquestador, no de este SPEC.
- **Validar `max_capture_retries`, `max_mismatch_retries` y
  `retry_backoff_s`** contra el comportamiento real del pipeline de
  Visión (latencia de captura + inferencia YOLOv8m) — placeholders sin
  medir, mismo patrón que M7/M8.
- **Latencia total del ciclo movimiento → verificación** (settle del
  brazo + adquisición de frame + inferencia) — no medida.
- Confirmar si el FOV real de la ESP32-CAM, una vez definida la pose de
  verificación (punto anterior), sigue cubriendo correctamente las 64
  casillas sin recorte de bordes.

## 8. Plan de pruebas

### 8.1 `test_verification_core.py`

| Caso                                                                                                 | Verifica                                                                                                |
| ---------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------- |
| `diff_matrices` sin discrepancias                                                                    | Lista vacía                                                                                             |
| `diff_matrices` con discrepancias (esperado≠actual, incluyendo casos vacía↔pieza)                    | Lista completa y correcta de `SquareMismatch`, notación algebraica correcta                             |
| `verify_move` con lectura válida que coincide al primer intento                                      | `status=MATCH`, `capture_attempts=1`, `mismatch_attempts=0`                                             |
| `verify_move` con falla de captura transitoria (1-2 veces), luego válida                             | Reintenta dentro de `max_capture_retries`, éxito final, `capture_attempts` refleja los intentos         |
| `verify_move` con falla de captura persistente                                                       | `VerificationCaptureError` tras agotar `max_capture_retries`                                            |
| `verify_move` con discrepancia transitoria, luego coincide en recaptura                              | `status=MATCH`, `mismatch_attempts > 0`, no se lanza excepción                                          |
| `verify_move` con discrepancia persistente                                                           | `PhysicalStateMismatchError` tras agotar `max_mismatch_retries`, `result.mismatches` correcto           |
| `verify_move` con frame_provider() lanzando VisionError (fallo de conexión), 1-2 veces, luego válido | Se trata igual que una falla de captura de Visión: reintenta dentro de max_capture_retries, éxito final |
| `verify_move` con frame_provider() lanzando VisionError de forma persistente                         | VerificationCaptureError tras agotar max_capture_retries (antes: se escapaba sin control)               |

### 8.2 `test_verification_main.py`

| Caso                                           | Verifica                                                               |
| ---------------------------------------------- | ---------------------------------------------------------------------- |
| CLI con imagen y `--expected-fen` coincidentes | Salida `MATCH`, código de salida `0`                                   |
| CLI con `--expected-fen` que no coincide       | Reporte de discrepancias impreso, código de salida distinto de `0`     |
| CLI con imagen sin tablero detectable          | `BoardNotFoundError` propagado como error de CLI, código de salida `1` |
