# M10_SPEC — chess_orchestrator — Orquestador / Comunicación

**Estado:** Implementado (pendiente de V&V). Depende de M0-M9, todos implementados.

## 0. Decisiones de producto resueltas para este diseño

| #   | Decisión (GENERAL_SPEC §5)                                                                | Resolución adoptada                                                                                                                                                                                             |
| --- | ----------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1   | Color del robot para el primer movimiento                                                 | **Configurable por partida** (`M10Config.robot_color: Literal["w","b"]`), no hardcodeado. El loop determina la rama (turno humano/motor) comparando `board.turn` contra `robot_color`, no asumiendo quién abre. |
| 2   | Política ante `PhysicalStateMismatchError`                                                | **Pausa + corrección manual + reverificación**, con límite (`max_manual_correction_cycles`). Al agotar el límite → aborto de partida (no queda pausa indefinida sin salida). Ver §5 y §6.                       |
| 3   | Pose home/verificación                                                                    | Pose única (`HOME_POSE`) **derivada geométricamente** a partir de casillas ya calibradas por M0 — sin tocar M0 ni exigir nueva medición manual. Ver §3.                                                         |
| 4   | Reintento captura turno humano (`BoardNotFoundError`/`LowConfidenceDetectionError`)       | `max_human_capture_retries = 3`, backoff corto — mismo criterio que los placeholders ya existentes en M9.                                                                                                       |
| 5   | Distribución ESP32-CAM vs. laptop                                                         | Se mantiene 100% del cómputo en laptop (sin cambios sobre M1).                                                                                                                                                  |
| 6   | Inventario de piezas de repuesto para promoción                                           | Contador en memoria por color, gestionado por M10 (no persistente entre sesiones).                                                                                                                              |
| 7   | Sesión no encontrada (`CalibrationSessionNotFoundError` / `JointMapSessionNotFoundError`) | Bloquear el inicio con mensaje explícito indicando el CLI manual correspondiente — **sin auto-disparo**.                                                                                                        |

⚠️ **Sigue abierto, no bloqueante (mitigado defensivamente):** confirmar contra el código real de `chess_verification` / `chess_vision.camera_capture` si `verify_move` captura `VisionError` base o solo sus subtipos (gap señalado en `M1_SPEC_M10.md`). Mitigación adoptada aquí: M10 captura `VisionError` de forma amplia alrededor de **cualquier** llamada al pipeline de Visión (M1+M2/3), sin depender de esa confirmación.

## 1. Objetivo y alcance

M10 es el único módulo con estado mutable de partida y con ciclo de vida de recursos costosos/persistentes: motor Stockfish, conexión Serial (Arduino), conexión HTTP (ESP32-CAM), `JointMap` cacheado. Orquesta dos sub-flujos distintos por turno:

- **Turno humano**: Visión → `chess_brain` (parseo). No invoca M6/M7/M8 — la jugada ya se ejecutó físicamente por la mano del humano.
- **Turno motor**: `chess_brain` → M6 (plan físico) → M7 (cinemática) → M8 (ejecución) → M9 (verificación).

No implementa lógica de ajedrez, IK, visión ni control de servos — es puramente coordinación, manejo de estado y manejo de errores entre módulos ya implementados.

## 2. Arquitectura general

Proceso único Python (mismo criterio que el resto del sistema). Dos fases claramente separadas:

```plaintext
FASE 0 — Setup de sesión (una vez)
  └─ Config → Conexiones (ESP32, Arduino) → CalibrationMap (M0) → HOME_POSE (§3)
     → JointMap (M7) → home inicial (M8) → calibrate_orientation (M2/3)
     → init_engine (M4/5) → chess.Board() inicial → inventario spares

FASE 1 — Loop de partida (por turno, hasta game_status != "ongoing"/"check")
  └─ ¿board.turn == robot_color?
       NO  → Sub-flujo turno humano  (§4.2)
       SÍ  → Sub-flujo turno motor   (§4.3)

FASE 2 — Cierre de sesión
  └─ HOME_POSE → engine.quit() → cerrar Serial/HTTP → log de resultado
```

## 3. `HOME_POSE`: pose única de home/parking y de verificación

**Decisión:** una sola pose sirve para ambos roles (parking al inicio/fin de sesión, y posición segura antes de cada `verify_move`), en vez de dos poses distintas. Justificación: se usa antes de cada `process_frame`/`verify_move` (múltiples veces por partida) y en el arranque/cierre (2 veces); no hay evidencia de que requieran geometrías distintas, y mantener una sola reduce superficie de calibración/prueba. Si en integración real se detecta que la pose de parking necesita estar más retraída (servos en reposo) que la de verificación (ciclo rápido), se puede separar sin romper el diseño — es un parámetro, no una decisión estructural.

**Derivación (sin tocar M0, sin nueva medición manual):**

1. A partir del `CalibrationMap` ya construido por M0, tomar los `ArmPoint` de las casillas de esquina (`a1`, `h1`, `a8`, `h8`) — ya forman parte de las 64 entradas existentes, no requieren nada nuevo.
2. Calcular el centro del tablero como promedio de esas 4 esquinas.
3. Elegir una arista de referencia (configurable, por defecto la más alejada de las zonas `DISCARD_*`/`SPARE_*` para minimizar interferencia con esas trayectorias) y extrapolar un punto más allá de esa arista, en la dirección `centro → esquina`, por un margen configurable `SAFE_VIEW_MARGIN_MM` (nuevo placeholder, mismo estatus que `SAFE_TRAVEL_HEIGHT_MM`).
4. Altura: reutilizar `SAFE_TRAVEL_HEIGHT_MM` (M7) salvo que se demuestre insuficiente para evitar sombra, en cuyo caso se introduce `HOME_HEIGHT_MM` independiente.
5. El punto resultante se inyecta como entrada sintética `calibration_map["HOME_POSE"] = ArmPoint(...)` **antes** de invocar `build_joint_map`, para que el `JointMap` resultante incluya sus ángulos precalculados igual que cualquier otra ubicación.

**Riesgos que este diseño deja explícitamente abiertos (no resueltos por geometría sola):**

- ⚠️ **Debe confirmarse contra el código real de M0/M7** si `build_calibration_map`/`build_joint_map` aceptan una clave adicional fuera del conjunto fijo de 68 (64 casillas + 4 `Zone`), o si validan/rechazan claves desconocidas. Si rechazan, la alternativa es mantener `HOME_POSE` en un `JointMap` paralelo, calculado con las mismas herramientas de IK pero fuera del `build_joint_map` estándar — mismo resultado, distinto punto de inyección.
- ⚠️ Un punto fuera del _bounding box_ del tablero en XY **no garantiza** ausencia de sombra/oclusión sobre la cámara cenital real — eso depende de FOV, altura de montaje y geometría del brazo, ninguno modelado en los specs actuales. **Mitigación obligatoria:** validación empírica de una sola vez al inicio de cada sesión — mover el brazo a `HOME_POSE`, capturar un frame, y correr `locate_board`/`process_frame` como chequeo de sanidad (o inspección visual humana) antes de confiar en la pose para el resto de la partida. Si falla, ajustar `SAFE_VIEW_MARGIN_MM` o la arista de referencia y reintentar — no hay recuperación automática de esto en v1.
- Si la validación empírica demuestra que ningún punto derivado geométricamente es suficiente, la alternativa de respaldo es la Opción A original (nuevo punto físico medido, extendiendo el protocolo de M0) — se difiere deliberadamente hasta comprobar que hace falta (evitar rediseñar un módulo con 28/28 tests sin evidencia de que sea necesario).

## 4. Fases del ciclo de vida

### 4.1 Setup de sesión (una vez)

1. Cargar `M10Config` (ver §7).
2. Conectar ESP32-CAM: probar `fetch_frame` una vez (fail-fast si la IP no responde).
3. Conectar Arduino (`SerialActuatorDriver`): **antes de abrir el puerto**, exigir confirmación humana explícita de que el brazo está vacío y en reposo (mitigación manual del riesgo de reset por DTR — ver §8; no hay sensor de gripper que lo confirme por software).
4. `load_calibration_session`; si `CalibrationSessionNotFoundError` → abortar arranque, mensaje indicando `uv run chess-calibration ...`.
5. Derivar e inyectar `HOME_POSE` (§3).
6. `load_joint_map_session` o `build_joint_map` (costoso, minutos); si `JointMapSessionNotFoundError` → igual que el punto 4, sin auto-disparo.
7. Mover brazo a `HOME_POSE` (`execute_trajectory` con un único `ArmWaypoint`).
8. Validación empírica de `HOME_POSE` (§3) — bloquea el arranque si falla.
9. Capturar frame con tablero en posición inicial → `calibrate_orientation` (una vez, cachear `Orientation` para toda la partida). Captura `OrientationAmbiguousError` → abortar arranque, requiere corrección física del tablero.
10. `init_engine` (Stockfish) → captura `EngineError`.
11. `chess.Board()` inicial; `robot_color` desde config.
12. Inicializar `spare_queen_count = {"w": 1, "b": 1}` (contra `BOM.md` §5: 1 dama de repuesto por color).

### 4.2 Turno humano

a. Señal de "jugada física completada" (mecanismo de UX **no resuelto** — ver §9, pendiente).
b. Confirmar brazo en `HOME_POSE`.
c. `fetch_frame` con reintentos ante `VisionError` amplio (ver mitigación §0).
d. `process_frame` con reintentos (`max_human_capture_retries=3`) ante `BoardNotFoundError`/`LowConfidenceDetectionError`.
e. `board_before = board.copy()`; `parse_vision_input(vision_input, board)` (muta `board`). Captura `IllegalStateError` → pausar, solicitar recaptura o corrección física antes de reintentar.
f. `build_move_result(board, move, board_before)` — se usa para registrar/verificar `game_status` (jaque mate/tablas también pueden ocurrir en turno humano), aunque no se envía a M6.
g. Si `game_status` terminal → fin de partida (§4.4).

### 4.3 Turno motor

a. `board_before = board.copy()`; `get_best_move(board, engine)`. Captura `EngineError` — sin política de timeout definida por M4/5; M10 fija un timeout duro adicional sobre `think_time` y, si se excede, intenta un reinicio del engine (`engine.quit()` + `init_engine`) una vez antes de abortar.
b. `board.push(move)`; `build_move_result(board, move, board_before)` → `MoveResult`.
c. Si `move_result.is_promotion`: verificar `spare_queen_count[color] > 0` **antes** de continuar; si es 0 → pausar, solicitar reposición manual (§6).
d. `plan_move(move_result, board_before)` (M6) → `PhysicalPlan`. Captura `UnsupportedPromotionError` (no debería ocurrir dado que Stockfish no subpromueve salvo forzado; si ocurre, mismo tratamiento que un mismatch: pausar y requerir intervención).
e. `plan_trajectory(physical_plan, joint_map)` (M7) → `ArmTrajectory`.
f. `execute_trajectory(...)` (M8) → `ExecutionReport`. Captura `TrajectoryExecutionError` → detener el flujo, brazo queda en última posición confirmada, requiere intervención humana (sin reintento automático, tal como documenta M8).
g. Mover brazo a `HOME_POSE`.
h. `verify_move(expected_matrix=board_to_matrix(board), ...)` (M9). Captura `VerificationCaptureError` (M9 ya reintentó internamente) y `PhysicalStateMismatchError` (ver §5).
i. Si `is_promotion` y verificación OK: `spare_queen_count[color] -= 1`.
j. Si `game_status` terminal → fin de partida (§4.4).

### 4.4 Cierre de sesión

Brazo a `HOME_POSE` → `engine.quit()` → cerrar Serial/HTTP → persistir resultado/log de partida (formato a definir, fuera de alcance de este diseño).

## 5. Tabla de manejo de errores

| Excepción                            | Origen                      | Política de M10                                                                                                                                                                                           |
| ------------------------------------ | --------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `CalibrationSessionNotFoundError`    | M0                          | Bloquear arranque, indicar CLI manual                                                                                                                                                                     |
| `JointMapSessionNotFoundError`       | M7                          | Bloquear arranque, indicar reconstrucción manual                                                                                                                                                          |
| `UnreachableLocationError`           | M7 (`build_joint_map`)      | Solo en setup — abortar arranque, no es error de partida en curso                                                                                                                                         |
| `OrientationAmbiguousError`          | M2/3                        | Bloquear arranque, requiere corregir posición física del tablero                                                                                                                                          |
| `EngineError`                        | M4/5                        | 1 reintento de reinicio del engine; si persiste, abortar partida                                                                                                                                          |
| `IllegalStateError`                  | M4/5 (`parse_vision_input`) | Pausar turno humano, solicitar recaptura/corrección                                                                                                                                                       |
| `VisionError` (base, incl. subtipos) | M1/M2/3                     | Reintentar hasta `max_*_capture_retries`; agotado → pausar y notificar                                                                                                                                    |
| `UnsupportedPromotionError`          | M6                          | Pausar, requiere intervención (no hay pieza física de repuesto en v1)                                                                                                                                     |
| `TrajectoryExecutionError`           | M8                          | Detener flujo, brazo congelado, requiere intervención humana — **sin reintento**                                                                                                                          |
| `VerificationCaptureError`           | M9                          | Pausar turno motor, requiere intervención (M9 ya agotó sus reintentos internos)                                                                                                                           |
| `PhysicalStateMismatchError`         | M9                          | Pausar → mostrar `result.mismatches` → esperar corrección manual → reverificar. Repetir hasta `max_manual_correction_cycles` (default 3); agotado → **abortar partida**, persistir estado para inspección |

## 6. Gestión de inventario de piezas de repuesto

Contador en memoria (`{"w": int, "b": int}`), inicializado en 1/1 (BOM §5). Se decrementa solo tras verificación exitosa de una jugada de promoción del motor. Si llega a 0 y se requiere una nueva promoción del motor, M10 pausa y solicita reposición manual de la dama física antes de continuar (no se gestiona reposición automática ni se persiste entre sesiones).

## 7. `M10Config` (consolidación de placeholders)

```python
@dataclass
class M10Config:
    # Identidad de partida
    robot_color: Literal["w", "b"]

    # Red / hardware
    esp32_cam_url: str
    serial_port: str

    # Reintentos propios de M10
    max_human_capture_retries: int = 3
    max_manual_correction_cycles: int = 3
    engine_hard_timeout_s: float = 5.0

    # HOME_POSE
    safe_view_margin_mm: float = 50.0  # placeholder sin validar
    reference_edge: Literal["a1-h1", "a1-a8", "h1-h8", "a8-h8"] = "a1-h1"

    # Passthrough a módulos ya existentes (no reinventar, solo centralizar)
    confidence_threshold: float = 0.5          # M2/3, M9
    max_capture_retries: int = 3               # M9
    max_mismatch_retries: int = 1              # M9
    retry_backoff_s: float = 0.5               # M9
    max_joint_speed_deg_s: float = 60.0        # M8
    gripper_settle_s: float = 0.4              # M8
    first_move_settle_s: float = 2.0           # M8
```

## 8. Riesgo de reconexión Arduino (reset por DTR)

Mitigación v1 (sin sensor de gripper que lo detecte por software): exigir confirmación humana explícita de "brazo vacío y en reposo" antes de abrir el puerto Serial, tanto en el arranque de sesión como en cualquier reconexión posterior a un `ActuatorConnectionError`. No se intenta reconexión automática silenciosa mientras el brazo pudiera estar sosteniendo una pieza.

## 9. CLI propuesta

```powershell
uv run chess-orchestrator --config <yaml>
```

## 10. Pendientes explícitos que quedan fuera de este diseño

- **Mecanismo de UX para "el humano ya movió"** (§4.2.a): no resuelto — candidatos: tecla/botón físico, comando de voz, detección automática por polling de visión (con el riesgo de falsos positivos a mitad de movimiento humano). Requiere decisión de producto adicional.
- Confirmar contra código real de M0/M7 si `calibration_map`/`build_joint_map` aceptan claves sintéticas adicionales (§3).
- Confirmar contra código real de `chess_verification`/`chess_vision.camera_capture` el alcance real de captura de `VisionError` en `verify_move` (§0).
- Formato y ubicación de persistencia del log de partida (§4.4) — no especificado.
- Validar experimentalmente todos los placeholders heredados (§7) contra hardware real antes de producción.
