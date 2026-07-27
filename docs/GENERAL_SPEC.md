# SPEC General — Proyecto Brazo Robótico para Ajedrez

## 1. Objetivo

Sistema robótico capaz de jugar una partida de ajedrez completa contra un
humano sobre un tablero físico: percibe el estado del tablero mediante
visión artificial, calcula la mejor jugada de respuesta, y la ejecuta
físicamente mediante un brazo robótico con pinza.

## 2. Alcance y hardware

**Hardware:**

- Tablero de ajedrez clásico, piezas físicas estándar.
- ESP32-CAM para captura de imágenes del tablero.
- Brazo robótico con pinza (gripper), controlado por Arduino UNO +
  PCA9685 vía Serial/USB — definido e implementado en M8, ver
  `M8_SPEC.md` §2.1.
- Laptop (Windows 11): ejecuta Visión, Motor de Decisión y Orquestador.

**Entorno de desarrollo:**

- Python 3.11
- VSCode
- `uv` (gestión de proyecto y dependencias)

## 3. Arquitectura general — Módulos del sistema

| #   | Módulo                       | Responsabilidad                                                                                               | Estado                                                                                                         | Spec de referencia             |
| --- | ---------------------------- | ------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------- | ------------------------------ |
| 0   | Calibración                  | Mapeo píxel ↔ casilla ↔ coordenada del brazo                                                                  | **Implementado**                                                                                               | SPEC — chess_calibration (M0)  |
| 1   | Captura de imagen            | ESP32-CAM obtiene el frame y lo envía a la laptop                                                             | **Implementado** (SPEC + firmware de referencia listos; falta flashear/validar en hardware real)               | SPEC — chess_capture (M1)      |
| 2   | Detección del tablero        | Localizar las 64 casillas en la imagen                                                                        | **Implementado** (detección clásica con OpenCV, sin ML — ver nota al final de esta sección)                    | SPEC — chess_vision (M2-3)     |
| 3   | Clasificación de piezas      | Identificar tipo/color de pieza por casilla                                                                   | **Implementado** (modelo pretrained de terceros, sin entrenamiento propio — ver nota al final de esta sección) | SPEC — chess_vision (M2-3)     |
| 4   | Estado del juego             | Mantener el `chess.Board` autoritativo, inferir la jugada humana desde la matriz de Visión, validar legalidad | **Implementado**                                                                                               | SPEC — chess_brain (M4-5)      |
| 5   | Motor de decisión            | Calcular la mejor jugada vía Stockfish                                                                        | **Implementado**                                                                                               | SPEC — chess_brain (M4-5)      |
| 6   | Planificación de movimiento  | Traducir la jugada en una secuencia de acciones físicas (normal / captura / enroque / promoción)              | **Implementado**                                                                                               | SPEC — chess_planner (M6)      |
| 7   | Cinemática inversa           | Coordenadas cartesianas → ángulos de articulaciones                                                           | **Implementado**                                                                                               | SPEC — chess_kinematics (M7)   |
| 8   | Control de actuadores        | Ejecutar trayectoria + control de pinza (alturas de aproximación, apertura/cierre)                            | **Implementado**                                                                                               | SPEC — chess_actuators (M8)    |
| 9   | Verificación post-movimiento | Confirmar que el tablero físico coincide con el estado esperado                                               | **Implementado**                                                                                               | SPEC — chess_verification (M9) |
| 10  | Orquestador / comunicación   | Coordinar el ciclo completo y la comunicación entre dispositivos                                              | Pendiente                                                                                                      | —                              |

> Nota: dentro de M4-5 existen además mini-módulos de interfaz (Entrada,
> Salida, simulador de Visión, presentación en consola, CLI de producto)
> ya implementados. Se documentan en el SPEC de chess_brain, no aquí, para
> no duplicar contrato.

---

> **M2/M3 no usan modelos entrenados por este proyecto.** M2 es
> geometría clásica (OpenCV); M3 usa un modelo YOLOv8m pretrained de
> un proyecto comunitario open-source, sin fine-tuning. Ver
> `M2_M3_SPEC.md`, para el detalle y la advertencia
> de licencia del modelo de terceros (sin licencia explícita
> declarada en su repositorio de origen — revisar antes de cualquier
> uso más allá de prototipo).

## 4. Contratos entre módulos

### 4.1 Definidos y estables

- **`VisionInput`** (M2/M3 → M4): matriz 8x8 (`BoardMatrix`, códigos
  `"wP"`, `"bK"`, `None`, etc.) + `side_to_move`.
- **`MoveResult`** (M4/M5 → M6): jugada resultante con metadatos completos
  (captura, enroque, captura al paso, promoción, FEN, estado del juego).
- **`IllegalStateError`, `EngineError`**: errores de contrato explícitos —
  el Orquestador debe manejarlos como señales de flujo, no como fallos
  silenciosos.
- **`BoardCorners`, `CameraOrientedGrid`** (M2 → M3, internos a
  `chess_vision`): geometría del tablero detectado, con perspectiva real
  preservada por casilla. No son parte del contrato hacia `chess_brain`
  (eso sigue siendo `VisionInput`), pero quedan documentados como
  estables dentro de `chess_vision`.
- **`PhysicalPlan`** (M6 → M7): secuencia ordenada de `PieceTransfer`
  (origen, destino, pieza, color). Origen/destino pueden ser casillas
  del tablero o zonas simbólicas (`Zone`: `DISCARD_WHITE/BLACK`,
  `SPARE_WHITE/BLACK`).
- **`CalibrationMap`** (M0 → M7): `dict[Location, ArmPoint]` con las 64
  casillas más las 4 `Zone` de `chess_planner`, resueltas a coordenadas
  cartesianas del brazo vía medición manual.
- **`ArmTrajectory`** (M7 → M8): secuencia ordenada de `ArmWaypoint`
  (ángulos de las 5 articulaciones activas + acción de pinza + tipo de
  waypoint `TRANSIT`/`GRASP`). Resuelve el pendiente "M7 → M8: formato
  de ángulos de articulación / trayectoria" de la versión anterior de
  este documento.
- **`ExecutionReport`** (M8 → M9): resumen de qué `ArmWaypoint` se
  enviaron y confirmó el microcontrolador durante la ejecución de una
  `ArmTrajectory`. Resuelve parcialmente el pendiente "M8 → M9: formato
  del estado físico verificado" — NO es verificación física real; M9
  sigue siendo responsable de comparar el tablero físico contra el
  estado esperado vía visión.
- **`VerificationResult`** (M9, interno / hacia M10): resume la
  comparación entre el estado esperado (`chess_brain`, tras aplicar la
  jugada del robot) y el estado real reportado por Visión tras la
  ejecución física. A diferencia de `ExecutionReport` (M8), sí implica
  verificación física real vía Visión — pero limitada a las 64 casillas
  del tablero, no a las zonas de descarte/repuesto (ver
  `M9_SPEC.md` §2.1). Ante una discrepancia persistente,
  `chess_verification` lanza `PhysicalStateMismatchError` como señal de
  flujo explícita hacia el Orquestador — mismo patrón que
  `TrajectoryExecutionError` (M8).

Detalle completo de estos contratos en **SPEC — chess_brain (Módulos 4-5)**, **SPEC — chess_vision (Módulos 2-3)**, **SPEC — chess_planner (Módulo 6)**, **SPEC — chess_calibration (Módulo 0)**, **SPEC — chess_kinematics (Módulo 7)**, **SPEC — chess_actuators (Módulo 8)**, **SPEC — chess_verification (Módulo 9)** y **SPEC — chess_capture (Módulo 1)**.

### 4.2 Pendientes de definir

> Nota: formato de salida M2→M3 y manejo de incertidumbre en M3
> quedaron resueltos — ver `M2_M3_SPEC.md` (point-in-polygon + confianza
> por casilla con umbral de negocio separado del piso de ruido del detector).

- Validar la precisión real del pipeline M2-3 con hardware y tablero
  físico reales (no se pudo ejecutar con el modelo de piezas real en
  el entorno de desarrollo asistido — ver
  `M2_M3_SPEC.md`).
- Confirmar licencia del modelo de piezas de terceros antes de
  cualquier despliegue más allá de prototipo/uso personal.
- M9: pendiente qué hace el Orquestador (M10) ante un
  `PhysicalStateMismatchError` — ¿pausa indefinida, corrección manual +
  reverificación, aborto de partida? Decisión de producto no resuelta
  por M9.
- M6/M7 deben garantizar que cada `ArmTrajectory` termine en una pose
  que no oculte ni ensombrezca el tablero frente a la cámara —
  precondición de la que depende `chess_verification` (M9) para
  capturar una lectura confiable, no garantizada hoy por ningún módulo
  implementado (ver `M9_SPEC.md` §2.3, §7).

## 5. Decisiones arquitectónicas transversales

- **Proceso único, módulos importados**: M4-5 se implementaron como
  paquete Python importado en el mismo proceso (no microservicio), bajo
  criterio YAGNI. Se recomienda mantener el mismo criterio para M2-3 y
  M6-9 mientras no exista necesidad real de distribuir carga entre
  dispositivos físicos.
- **M10 como punto de decisión de distribución física**: es el módulo
  natural para decidir qué corre en la ESP32-CAM (captura) vs. qué corre
  en la laptop (clasificación, decisión, orquestación). Diseño pendiente.
- **Gestión de dependencias**: `uv`. Testing: `pytest` + `pytest-cov`.
- **Reutilización antes que entrenamiento propio**: para M2 y M3 se
  priorizó adoptar soluciones ya resueltas por la comunidad (geometría
  clásica + modelo pretrained) en vez de recolectar dataset y entrenar
  desde cero. Se recomienda aplicar el mismo criterio a futuros módulos
  de percepción antes de asumir que hace falta entrenar algo propio —
  mismo espíritu YAGNI ya declarado para la arquitectura de proceso
  único.
- **Excepción al patrón mono-lenguaje**: M8 es el primer módulo que no
  es puro Python — incluye un firmware C/C++ para el Arduino
  (`firmware/chess_arm_controller/`), fuera de `src/` y fuera del
  alcance de `uv`. El contrato Python (`chess_actuators`) sigue las
  mismas convenciones que el resto del proyecto; el firmware se rige
  por el protocolo Serial documentado en `M8_SPEC.md` §3, no por
  `pytest`.

## 6. Estado actual y siguiente enfoque

- **M0 (Calibración)** implementado (`chess_calibration`): resuelve
  `Location -> ArmPoint` (64 casillas + 4 zonas) a partir de medición
  manual del tablero y las zonas físicas, con validación de geometría
  y persistencia de sesión (recalibración una vez por partida). Cubierto
  con 28 tests. Ver SPEC — chess_calibration (Módulo 0).
- **M2 (Detección del tablero)** y **M3 (Clasificación de piezas)**
  implementados sobre soluciones ya existentes de la comunidad (sin
  entrenamiento propio), con un producto funcional standalone
  (`vision_main.py`) que corre el pipeline completo sobre una imagen local y
  muestra entrada/salida exactas. Pendiente de validación con hardware
  y tablero físico reales por parte del usuario.
- **M4 (Estado del Juego)** y **M5 (Motor de Decisión)** implementados
  y validados end-to-end con Stockfish real, incluyendo un CLI funcional
  para jugar partidas completas sin depender de Visión real.
- **M6 (Planificación de Movimiento)** implementado (`chess_planner`):
  traduce `MoveResult` a `PhysicalPlan` para movimiento normal, captura,
  enroque, captura al paso y promoción (política "solo Dama"). Cubierto
  con 15 tests. Ver SPEC — chess_planner (Módulo 6).
- **M7 (Cinemática Inversa)** implementado (`chess_kinematics`):
  resuelve IK vía Evolución Diferencial (una vez por sesión, cacheada en
  `JointMap`) y traduce `PhysicalPlan` a `ArmTrajectory` (waypoints con
  altura de tránsito segura). Cubierto con 21 tests. Ver SPEC —
  chess_kinematics (Módulo 7).
- **M8 (Control de Actuadores)** implementado (`chess_actuators`):
  traduce `ArmTrajectory` a comandos Serial hacia Arduino UNO + PCA9685
  (protocolo en `M8_SPEC.md` §3), sin interpolación fina — temporización
  a nivel de waypoint — y con reintentos acotados + congelamiento en
  sitio ante fallos de comunicación. Incluye firmware de referencia
  (`firmware/chess_arm_controller/`). Cubierto con 44 tests. Ver SPEC —
  chess_actuators (Módulo 8).
- **M9 (Verificación post-movimiento)** implementado
  (`chess_verification`): compara el `BoardMatrix` esperado contra el
  reportado por Visión tras cada jugada del robot, con reintentos
  diferenciados por tipo de fallo (falla de captura vs. discrepancia de
  estado) y escalación explícita (`PhysicalStateMismatchError`) sin
  intento de autocorrección. Cubierto con 13 tests. Alcance limitado a
  las 64 casillas del tablero (no zonas) y sujeto a una precondición
  sobre la pose del brazo aún no garantizada por M6/M7. Ver SPEC —
  chess_verification (Módulo 9).
- **Siguiente enfoque:** con M0 y M2-9 cubiertos (calibración física →
  imagen → posición → jugada → plan físico simbólico → ángulos de
  articulación → ejecución física sobre el brazo → verificación del
  resultado), el cuello de botella pasa a ser el **Módulo 10
  (Orquestador)**, que debe: (a) coordinar el ciclo completo turno a
  turno entre M0/M2-9 ya implementados; (b) definir su política ante
  `PhysicalStateMismatchError` (M9) y ante los demás errores de flujo ya
  definidos (`IllegalStateError`, `UnreachableLocationError`,
  `TrajectoryExecutionError`, `CalibrationSessionNotFoundError`); y (c)
  garantizar, en conjunto con M6/M7, la pose de verificación fuera de
  cámara de la que depende M9 (ver SPEC — chess_verification, Módulo 9,
  §2.3). Sigue pendiente además M1 (captura de imagen ESP32-CAM →
  laptop).

## 7. Pendientes generales del proyecto

- Definir política de color/`side_to_move` del robot para el primer
  movimiento de una partida (decisión de producto, no solo técnica).
- Definir manejo de desincronización cuando Verificación (M9) detecte que
  el estado físico no coincide con lo esperado.
- Ejecutar el protocolo de medición física de M0 (`M0_SPEC.md` §4) con
  el tablero, las zonas y el brazo reales — el mecanismo ya existe,
  falta la medición sobre el hardware definitivo. Al medir, verificar
  además que las 4 esquinas queden dentro del radio de alcance del
  brazo (~355 mm, `BOM.md` §3): `chess_kinematics` (M7) ya lo detecta
  como `UnreachableLocationError`, pero recién al construir el
  `JointMap`, no antes.
- Medir físicamente `SAFE_TRAVEL_HEIGHT_MM` (altura de la pieza más
  alta, típicamente el Rey, + margen) y las tolerancias de posición/
  inclinación de `chess_kinematics` — placeholders sin validar, ver
  `M7_SPEC.md` §7.
- Verificar la convención de montaje de la pinza (eje de aproximación)
  contra el efector físico real — asunción no verificable sin hardware,
  ver nota en `kinematics_ik.py` (M7).
- Gestión de inventario de piezas de repuesto (cuántas quedan, cuándo
  reponerlas manualmente) — sin resolver, ver SPEC chess_planner §7.
- Ejecutar el protocolo de calibración física de los 6 servos
  (`M8_SPEC.md` §6) sobre el hardware real.
- Validar `max_joint_speed_deg_s`, `gripper_settle_s` y
  `first_move_settle_s` (`chess_actuators`) contra el comportamiento
  real de los MG996R — placeholders sin medir, ver `M8_SPEC.md` §9.
- Mitigar el auto-reset del Arduino UNO al abrir el puerto Serial
  (capacitor en RESET o similar) — ver `M8_SPEC.md` §3, §9.
- Definir posición de home/parking del brazo al iniciar/finalizar una
  sesión de juego, **y una pose de verificación tras cada jugada** de la
  que depende `chess_verification` (M9) para capturar sin oclusión —
  decisión de producto para M10/M6/M7, ver `M8_SPEC.md` §9 y
  `M9_SPEC.md` §2.3, §7.
- Definir la política del Orquestador (M10) ante
  `PhysicalStateMismatchError` (M9).
- Exponer `board_to_matrix` y `matrices_equal` en la superficie pública
  de `chess_brain` (`__init__.py`) — ya consumidos externamente por
  `chess_verification` (M9). Ver `M4_M5_SPEC.md` §4.7.
- Extender `chess_verification` (M9) a las zonas de descarte/repuesto,
  una vez resuelto el pendiente ya existente de M2/M3 sobre piezas
  detectadas fuera del polígono de las 64 casillas.
- Validar `max_capture_retries`, `max_mismatch_retries`,
  `retry_backoff_s` y `confidence_threshold` de `chess_verification`
  (M9) contra el comportamiento real del pipeline de Visión —
  placeholders sin medir, mismo patrón que M7/M8.

---

## Estructura del proyecto

```text
chess-robot-arm/
├── pyproject.toml
├── README.md
├── .python-version
├── src/
│   ├── chess_brain/        # M4-5: estado del juego, motor de decisión, CLI
│   ├── chess_vision/       # M2-3: detección de tablero, clasificación de piezas
│   ├── chess_planner/      # M6: planificación de movimiento físico
│   ├── chess_calibration/  # M0: calibración física del brazo
│   ├── chess_kinematics/   # M7: cinemática inversa y trayectoria fina
│   ├── chess_actuators/    # M8: control de actuadores, protocolo Serial
│   └── chess_verification/ # M9: verificación post-movimiento vía Visión
├── firmware/
│   ├── chess_arm_controller/    # firmware Arduino
│   └── chess_capture_esp32cam/  # firmware ESP32-CAM
├── tests/
│   ├── test_brain/
│   ├── test_vision/
│   ├── test_planner/
│   ├── test_calibration/
|   ├── test_kinematics/
|   ├── test_actuators/
|   └── test_verification/
└── .gitignore
```

## Requisitos previos

- Python 3.11
- [uv](https://docs.astral.sh/uv/) para gestión de proyecto y dependencias
- Binario de Stockfish para Windows ([descarga oficial](https://stockfishchess.org/download/))
- Peso del modelo YOLOv8 ([descarga oficial](https://github.com/siromermer/Dynamic-Chess-Board-Piece-Extraction/blob/main/chess-model-yolov8m.pt))
- Arduino IDE (o `arduino-cli`) + librería "Adafruit PWM Servo Driver Library", para compilar y cargar `firmware/chess_arm_controller/chess_arm_controller.ino`

## Instalación

```powershell
uv sync
```

Colocar el binario de Stockfish en:

```text
src/chess_brain/engine_binaries/stockfish.exe
```

Descargar el modelo de piezas (`chess-model-yolov8m.pt`, vía Git LFS) y
colocarlo en:

```text
src/chess_vision/models/chess-model-yolov8m.pt
```

Cargar el firmware del brazo (`firmware/chess_arm_controller/chess_arm_controller.ino`)
al Arduino UNO desde el Arduino IDE o `arduino-cli` — solo es necesario
una vez, o cada vez que cambie el firmware.

Colocar el archivo de calibración física de servos (ver `M8_SPEC.md`
§6) en:

```text
src/chess_actuators/servo_calibration.yaml
```

A diferencia de la sesión de calibración de M0, este archivo no se
regenera por partida: es una propiedad del hardware del brazo (ver
`M8_SPEC.md` §2.4).

## Uso

Jugar una partida completa contra Stockfish desde terminal (sin
depender de Visión ni del brazo físico):

```powershell
uv run chess-brain
```

Ejecutar el pipeline de visión sobre una imagen local:

```powershell
uv run chess-vision --plot
```

Ejecutar calibración sobre una muestra:

```powershell
uv run chess-calibration --plot
```

Ejecutar el control de actuadores sobre una trayectoria de prueba, sin
hardware real:

```powershell
uv run chess-actuators --simulate --calibration src/chess_actuators/servo_calibration.yaml --trajectory <ruta-a-trayectoria.json>
```

Contra el brazo físico:

```powershell
uv run chess-actuators --port COM3 --calibration src/chess_actuators/servo_calibration.yaml --trajectory <ruta-a-trayectoria.json>
```

Ejecutar la verificación post-movimiento sobre una imagen local (sin
depender de la ESP32-CAM ni del brazo físico):

```powershell
uv run chess-verification --image <ruta-imagen.jpg> --model src/chess_vision/models/chess-model-yolov8m.pt --expected-fen "<FEN esperado>"
```

Captura de frame:

```powershell
uv run chess-capture --url http://<ip-esp32-cam>/capture --output frame.jpg
```

## Pruebas

```powershell
uv run poe chess-test-brain
uv run poe chess-test-vision
uv run poe chess-test-planner
uv run poe chess-test-calibration
uv run poe chess-test-kinematics
uv run poe chess-test-actuators
uv run poe chess-test-verification
uv run poe chess-test
```

Alternativamente:

```powershell
uv run pytest --cov
```

## Estado del proyecto

Los módulos 0 y 2 a 9 (calibración, visión, motor de decisión,
planificación de movimiento, cinemática inversa, control de
actuadores y verificación post-movimiento) están implementados y
validados mediante simuladores y pruebas automatizadas. Los módulos 1
y 10 (captura de imagen y orquestación) están pendientes de diseño e
implementación.

### Limitaciones conocidas

- La precisión del modelo de piezas no ha sido validada aún con
  hardware y fotografías reales del tablero físico.
- El protocolo de comunicación entre ESP32-CAM y la laptop (M1) no
  está definido. El protocolo laptop↔controlador del brazo sí quedó
  definido e implementado en M8 (Serial/USB, ver `M8_SPEC.md` §3).
- M6 asume 4 zonas físicas nuevas (bandejas de descarte, reserva de
  piezas para promoción). M0 ya define cómo medirlas y resolverlas a
  coordenadas del brazo (`CalibrationMap`), pero falta ejecutar el
  protocolo de medición manual (`M0_SPEC.md` §4) sobre el hardware
  físico definitivo — no se ha hecho aún.
- M7 asume una convención de montaje de la pinza (eje de aproximación =
  eje Z del frame 6 del D-H) que no se ha podido verificar contra el
  hardware real. `SAFE_TRAVEL_HEIGHT_MM` y las tolerancias de posición/
  inclinación (`M7_SPEC.md` §7) son también placeholders a medir.
- Validado con datos de ejemplo: una geometría de tablero puede ser
  válida (`validate_board_geometry`, M0) y aun así quedar fuera del
  alcance físico del brazo (~355 mm, `BOM.md` §3) — se recomienda
  verificar el radio de las 4 esquinas antes de ejecutar la calibración
  completa.
- La calibración física de los 6 servos del brazo (ángulo↔pulso PWM
  por canal, `chess_actuators`) no ha sido medida sobre hardware real
  — ver `M8_SPEC.md` §2.4 y §6.
- El Arduino UNO se reinicia por defecto al abrirse la conexión Serial
  (toggle de DTR), lo que apaga los canales PWM hasta el primer
  comando — puede soltar una pieza sostenida si ocurre a mitad de
  sesión. Mitigación de hardware pendiente — ver `M8_SPEC.md` §3, §9.
- `max_joint_speed_deg_s`, `gripper_settle_s` y `first_move_settle_s`
  (`chess_actuators`) son placeholders conservadores sin validar
  contra los servos MG996R reales — ver `M8_SPEC.md` §9.
- La verificación post-movimiento (M9, `chess_verification`) cubre
  únicamente las 64 casillas del tablero, no las zonas de descarte ni
  de repuesto (ver `M9_SPEC.md` §2.1), y asume que el brazo termina la
  jugada en una posición que no ocluye ni ensombrece el tablero — algo
  que ningún módulo (M6/M7/M8) garantiza todavía (ver `M9_SPEC.md`
  §2.3, §7).
- `max_capture_retries`, `max_mismatch_retries`, `retry_backoff_s` y
  `confidence_threshold` de `chess_verification` (M9) son placeholders
  sin validar contra la latencia real del pipeline de Visión — ver
  `M9_SPEC.md` §7.
