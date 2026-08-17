# SPEC — chess_capture: Captura de Imagen (M1)

## 1. Alcance

Este documento cubre:

- **`chess_capture/chess_capture_esp32cam/`** (firmware C/C++ de referencia
  para la ESP32-CAM — fuera de `src/`, fuera del alcance de `uv`.)
- El **protocolo HTTP** entre la ESP32-CAM y la laptop (contrato nuevo)
- **`chess_capture/capture_main.py`** (nuevo — CLI de diagnóstico
  standalone de M1, análogo a `chess_vision/vision_main.py`)
- **Prueba** sobre `chess_capture/camera_capture.py`
  (`tests/test_vision/test_camera_capture.py` exitoso)

**Lo que este módulo NO hace:** M1 no decide orientación (M2/M3), no
clasifica piezas, no valida el estado del tablero. Su única
responsabilidad es que, ante una solicitud HTTP, la ESP32-CAM devuelva
un frame JPEG fresco de la escena. Tampoco redefine el contrato ya
implementado de `fetch_frame` — lo asume como dado y lo pone a prueba.

## 2. Enfoque técnico

- **Modelo de captura: bajo demanda (pull), no streaming continuo.**
  Ya fijado de facto por la firma existente de `fetch_frame(esp32_cam_url,
timeout)`: una llamada HTTP síncrona devuelve un único frame. Esto
  encaja con el patrón de uso real del proyecto — M0 no lo necesita en
  absoluto, M2/M3 y M9 solo necesitan un frame en momentos puntuales
  (calibración, lectura de jugada humana, verificación post-movimiento),
  nunca video continuo. Streaming MJPEG habría resuelto un problema que
  el proyecto no tiene, a cambio de mantener una conexión persistente y
  gestionar buffers dobles — complejidad injustificada (ver §10).
- **Un único endpoint, `GET /capture`.** Sin parámetros en v1: la
  resolución/calidad se fijan en el firmware (§5), no por request. Sin
  endpoint de _health-check_ separado (`/status`) — `fetch_frame`
  fallando ya es señal suficiente de que la cámara no responde; agregar
  un segundo endpoint sin un consumidor real hoy viola el mismo criterio
  YAGNI que el proyecto ya aplica en otros módulos (ver §10).
- **Red: WiFi en modo estación (STA) con IP estática**, no mDNS. Se
  prioriza simplicidad y previsibilidad (misma IP tras cada reinicio)
  sobre la conveniencia de un nombre de host — ver alternativas
  descartadas (§10). Excepcionalmente, podrá utilizarse DHCP para obtener
  una IP automática cuando la configuración de red lo requiera.
- **Placa asumida: ESP32-CAM variante AI-Thinker** (la más común y
  económica del mercado). El BOM especifica el sensor (OV3660) y la placa
  de programación ESP32-CAM MB. El driver `esp32-camera` autodetecta el sensor
  (OV2640/OV3660/OV5640) en tiempo de inicialización, así que no se requiere
  lógica propia para eso.

## 3. Decisiones de diseño

| Decisión                      | Valor                                                                    | Motivo                                                                                                                      |
| ----------------------------- | ------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------- |
| Modelo de captura             | Bajo demanda, `GET /capture`, un frame por request                       | Ya fijado por `fetch_frame`; encaja con el uso turno-a-turno del proyecto                                                   |
| Formato de imagen             | JPEG, generado en la propia ESP32-CAM (`PIXFORMAT_JPEG`)                 | Evita transmitir RAW (mucho más pesado); `fetch_frame` ya asume decodificar JPEG vía `cv2.imdecode`                         |
| Resolución / calidad          | `FRAMESIZE_UXGA` (1600×1200), calidad JPEG `12`                          | Balance inicial detalle/latencia para el sensor OV3660                                                                      |
| Buffering                     | `fb_count = 1`, `CAMERA_GRAB_LATEST`                                     | No hace falta doble buffer sin streaming continuo — un solo frame por request                                               |
| Red                           | WiFi STA, IP estática (preferible) configurada en firmware               | Predecible entre reinicios; evita dependencia de mDNS (librería extra, resolución no siempre confiable en redes domésticas) |
| Autenticación                 | Ninguna (v1)                                                             | Red local doméstica de confianza, revisar antes de cualquier despliegue fuera de prototipo                                  |
| Credenciales WiFi             | Header `wifi_config.h` no versionado, plantilla `.example` sí versionada | Mismo patrón que `servo_calibration.yaml` (M8): dato de hardware/entorno, no de código                                      |
| Reconexión WiFi               | Reintento no bloqueante en `loop()`, cada `WIFI_RETRY_INTERVAL_MS`       | Evita que una caída transitoria de WiFi deje el `WebServer` totalmente colgado                                              |
| Fallo de captura en el sensor | HTTP `503` + cuerpo de texto plano                                       | Distingue "el sensor no entregó frame" de un error de red; `fetch_frame` debe tratarlo como fallo                           |

## 4. Contrato del protocolo HTTP (M1 → `chess_capture.camera_capture.fetch_frame`)

Este es el contrato nuevo que define este SPEC. `fetch_frame` (ya
implementado) es el consumidor; el firmware (§5) es el proveedor.

**Request:**

```plaintext
GET /capture HTTP/1.1
Host: <ip-de-la-esp32-cam>
```

Sin parámetros, sin body, sin headers especiales requeridos.

**Response — éxito:**

```plaintext
HTTP/1.1 200 OK
Content-Type: image/jpeg
Content-Length: <n>

<bytes JPEG del frame>
```

**Response — fallo de captura** (el sensor no entregó un frame válido,
p. ej. `esp_camera_fb_get()` devolvió `NULL`)

```plaintext
HTTP/1.1 503 Service Unavailable
Content-Type: text/plain

capture failed
```

**Comportamiento esperado del lado receptor** (ya implementado, no
redefinido aquí — documentado para dejar explícita la dependencia):
`fetch_frame` debe lanzar `VisionError` tanto si la conexión falla
(timeout, host inalcanzable) como si la respuesta no es un JPEG
decodificable — incluyendo el caso `503` de arriba, cuyo cuerpo (texto
plano) no es un JPEG válido y por lo tanto `cv2.imdecode` debería
devolver `None`. **Punto a validar explícitamente** contra la
implementación real: si `fetch_frame` no revisa `response.status_code`
antes de intentar decodificar, este caso igual queda cubierto por la
rama de "decodificación falló" — pero conviene un test explícito para
no depender de esa coincidencia (ver §12 y la nota crítica en §11).

## 5. Diseño interno — Firmware (ESP32-CAM)

### 5.1 Estructura de archivos

```text
chess_capture/chess_capture_esp32cam/
├── chess_capture_esp32cam.ino   # setup(), loop(), handler HTTP
├── camera_pins.h                # mapeo de pines — variante AI-Thinker
├── capture_config.h             # resolución/calidad — SÍ versionado
├── wifi_config.h.example        # plantilla de credenciales — SÍ versionado
└── wifi_config.h                # credenciales reales — NO versionado (.gitignore)
```

### 5.2 `capture_config.h`

```cpp
#pragma once

// Placeholders
#define FRAME_SIZE          FRAMESIZE_UXGA   // 1600x1200
#define JPEG_QUALITY         10               // 0-63, menor = mejor calidad / más peso
#define WIFI_RETRY_INTERVAL_MS  5000
#define WIFI_CONNECT_TIMEOUT_MS 15000
```

### 5.3 `wifi_config.h.example`

```cpp
#pragma once

#define WIFI_SSID       "TU_RED_WIFI"
#define WIFI_PASSWORD   "TU_PASSWORD"

// IP estática recomendada - Ajustar a red local
#define USE_STATIC_IP   true
#define STATIC_IP       192, 168, 1, 50
#define GATEWAY_IP      192, 168, 1, 1
#define SUBNET_MASK     255, 255, 255, 0

// Copiar este archivo como wifi_config.h (NO versionado) y completar
// con las credenciales/IP reales antes de compilar.
```

### 5.4 `camera_pins.h` (variante AI-Thinker)

```cpp
#pragma once

#define PWDN_GPIO_NUM     32
#define RESET_GPIO_NUM    -1
#define XCLK_GPIO_NUM      0
#define SIOD_GPIO_NUM     26
#define SIOC_GPIO_NUM     27
#define Y9_GPIO_NUM       35
#define Y8_GPIO_NUM       34
#define Y7_GPIO_NUM       39
#define Y6_GPIO_NUM       36
#define Y5_GPIO_NUM       21
#define Y4_GPIO_NUM       19
#define Y3_GPIO_NUM       18
#define Y2_GPIO_NUM        5
#define VSYNC_GPIO_NUM    25
#define HREF_GPIO_NUM     23
#define PCLK_GPIO_NUM     22
```

### 5.5 `chess_capture_esp32cam.ino` — diseño

Responsabilidades de `setup()`: inicializar cámara (`esp_camera_init`),
conectar WiFi (bloqueante con timeout, imprime la IP asignada por
Serial para el protocolo de validación manual de §9), registrar el
handler de `/capture` e iniciar el `WebServer`.

Responsabilidades de `loop()`: atender requests (`server.handleClient()`)
y, sin bloquear, revisar periódicamente el estado de WiFi para
reconectar si se cayó (§3 — reconexión no bloqueante).

El handler de `/capture` llama a `esp_camera_fb_get()`; si devuelve
`NULL`, responde `503` (§4); si devuelve un frame válido, lo envía como
`image/jpeg` y libera el buffer con `esp_camera_fb_return()` — crítico:
no liberar el buffer agota la memoria del sensor tras pocos requests.

Ver el archivo `chess_capture_esp32cam.ino` para la implementación completa de referencia.

## 6. Diseño interno — Lado receptor (Python, ya implementado)

`chess_capture/camera_capture.py` **no se modifica** en este SPEC — su
contrato ya quedó fijado en `M2_M3_SPEC.md` §6.6:

```python
def fetch_frame(esp32_cam_url: str, timeout: float = 5.0) -> RawFrame:
    """Descarga un frame JPEG desde el endpoint HTTP de la ESP32-CAM y
    lo decodifica (cv2.imdecode) a RawFrame. Lanza VisionError si falla
    la conexión o la decodificación."""
```

La contribución de M1 sobre el lado Python se limita a dos cosas
nuevas:

### 6.1 `chess_capture/capture_main.py` (nuevo)

CLI de diagnóstico standalone, análogo a `vision_main.py` pero solo
para probar la captura en aislamiento (sin correr el pipeline de
detección/clasificación completo):

```python
def main() -> None:
    """--url (requerido): URL completa del endpoint /capture.
    --output (default: captured_frame.jpg): dónde guardar el frame.
    --timeout (default: 5.0): pasado tal cual a fetch_frame.
    Imprime shape del frame decodificado, tiempo total de la request,
    y guarda el JPEG localmente con cv2.imwrite."""
```

Registrado en `pyproject.toml` como script `chess-capture`, mismo
patrón que `chess-vision`, `chess-calibration`, etc.

### 6.2 `tests/test_vision/test_camera_capture.py`

Ver plan de pruebas completo. Las pruebas están
escritos contra el contrato tal como está documentado — asumen que
internamente usa `requests.get(url, timeout=timeout)` única
dependencia HTTP ya declarada en el proyecto.

## 7. Estructura del proyecto

```text
chess-robot-arm/
├── src/
│   └── chess_capture/                     # M1
│       ├── camera_capture.py
│       ├── capture_main.py
│       └── chess_capture_esp32cam/        # Firmware
│           ├── chess_capture_esp32cam.ino
│           ├── camera_pins.h
│           ├── capture_config.h
│           ├── wifi_config.h.example
│           └── wifi_config.h              # no versionado
└── tests/
    └── test_vision/
        └── test_camera_capture.py
```

Del lado firmware: paquete de placas "esp32 by Espressif Systems"
(Arduino IDE / Boards Manager) — trae `esp_camera.h` y `WebServer.h`;
no se requieren librerías de terceros adicionales.

## 8. Setup (Windows 11 + Arduino IDE)

1. Instalar el paquete de placas ESP32 (**Boards Manager** → buscar `"esp32"` → Espressif Systems).
2. Seleccionar placa **"AI Thinker ESP32-CAM"**, esquema de particiones **"Huge APP (3MB No OTA/1MB SPIFFS)"**, y PSRAM **"Enabled"** (habilitada).
3. Copiar `wifi_config.h.example` a `wifi_config.h` y completar SSID, password e IP estática de tu red.
4. Conectar el módulo **ESP32-CAM-MB** directamente a la laptop vía cable USB (el módulo MB incluye el convertidor USB-Serial CH340 y gestiona el auto-reset).
5. Compilar y subir `chess_capture_esp32cam.ino`.
6. Abrir el Monitor Serial a **115200** baudios (presionar el botón RESET en la placa MB si es necesario) y confirmar la IP asignada.

> **Nota de flujo de datos y comunicación:**
> [ESP32-CAM] ── (Wi-Fi) ──> [Red Local / Router] ── (HTTP GET) ──> [Laptop]

## 9. Protocolo de validación manual (sin hardware de brazo ni Visión)

Mismo espíritu que el protocolo de medición de M0 (`M0_SPEC.md` §4):
procedimiento, no código automatizado — el firmware no corre bajo
`pytest` (mismo criterio que el firmware de M8).

1. Con el firmware flasheado y la ESP32-CAM en la misma red que la
   laptop, confirmar la IP por Serial Monitor (paso 6 de §8).
2. `curl http://<ip>/capture --output imgs/capture/test.jpg` y confirmar que
   `test.jpg` es un JPEG válido (se abre con cualquier visor).
3. `uv run chess-capture --url http://<ip>/capture --output imgs/capture/frame.jpg`
   y confirmar `shape` esperado y una latencia total razonable (ver
   nota de placeholder en §11 — no hay un umbral validado aún).
4. `uv run chess-vision --image imgs/capture/frame.jpg --plot` (pipeline completo
   de M2-3) para confirmar que el frame capturado es utilizable sin
   cambios por el resto del sistema.

## 10. Alternativas evaluadas y descartadas

| Alternativa                                              | Por qué se descartó para v1                                                                                                                                                                                             |
| -------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Streaming MJPEG continuo**                             | El proyecto solo necesita un frame en momentos puntuales (M0, M2-3, M9), nunca video continuo; además ya está descartado de facto por la firma de `fetch_frame` (bajo demanda)                                          |
| **Endpoint `/status` adicional**                         | Sin consumidor real hoy — `fetch_frame` fallando ya es señal suficiente de cámara no disponible. Se puede agregar cuando M10 lo necesite explícitamente                                                                 |
| **mDNS (`esp32cam.local`) en vez de IP estática**        | Librería adicional, resolución no siempre confiable en redes domésticas/routers baratos; IP estática es más simple y predecible entre reinicios                                                                         |
| **Autenticación en el endpoint** (token, basic auth)     | Red local doméstica de confianza (v1, prototipo) — mismo criterio de riesgo aceptado que el modelo de terceros de M2/M3 (`M2_M3_SPEC.md` §3). Reconsiderar si se despliega fuera de prototipo                           |
| **Resolución de parámetros por query string** (`?size=`) | Ningún otro módulo del proyecto soporta reconfiguración en tiempo de ejecución vía red; los placeholders de resolución/calidad se ajustan y se vuelven a flashear, mismo patrón que los demás placeholders del proyecto |

## 11. Nota crítica — brecha potencial M1 ↔ M9 (a validar)

`M9_SPEC.md` §4.2 describe que `verify_move` reintenta "ante
`BoardNotFoundError` / `LowConfidenceDetectionError`" — los dos
subtipos concretos que lanza `process_frame` (M2-3). Pero
`frame_provider()` (en producción, `fetch_frame`, definido en este
SPEC) lanza el `VisionError` **base** ante un fallo de red o de
decodificación — no necesariamente uno de esos dos subtipos.

Si la implementación real de `verify_move` capturó específicamente
`BoardNotFoundError`/`LowConfidenceDetectionError` en vez de
`VisionError` en general, una caída de WiFi de la ESP32-CAM (algo que
este SPEC hace plausible y hasta esperable — ver reconexión en §3) se
propagaría sin control fuera de `verify_move`, saltándose la política
de reintentos y `VerificationCaptureError` que M9 ya implementó y
documentó como su comportamiento esperado.

## 12. Plan de pruebas

### 12.1 `test_camera_capture.py` (nuevo — Python, mockeado, sin hardware)

| Caso                                                 | Verifica                                              |
| ---------------------------------------------------- | ----------------------------------------------------- |
| Fetch exitoso, respuesta 200 con JPEG válido         | `RawFrame` con forma `(H, W, 3)`, sin excepción       |
| Respuesta HTTP no-200 (p. ej. 503 de §4)             | `VisionError`                                         |
| Respuesta 200 pero cuerpo no decodificable como JPEG | `VisionError` (vía `cv2.imdecode` devolviendo `None`) |
| Timeout de conexión                                  | `VisionError`, respeta el parámetro `timeout`         |
| Host inalcanzable / conexión rechazada               | `VisionError`                                         |

## 13. Pendiente (fuera de alcance de este SPEC)

- **Validar la brecha M1↔M9 de §11** contra el código real de
  `chess_verification.verify_move` — bloqueante antes de integrar M1 en
  una partida real con verificación post-movimiento activa.
- Validar `FRAME_SIZE`/`JPEG_QUALITY` (placeholders, §3) contra latencia
  real de WiFi y contra la calidad de detección de M2/M3 con fotos
  reales — mismo patrón de placeholders sin medir que M7/M8/M9 ya
  tienen documentado.
- Definir y reservar la IP estática real dentro de la red del usuario
  (o reserva DHCP en el router) — depende de la infraestructura de red
  del usuario, fuera del alcance de software.
- Definir política ante desconexión prolongada de WiFi (reintento
  indefinido vs. reinicio del propio ESP32 vs. señal de error explícita
  hacia el Orquestador) — decisión de producto para M10, análoga al
  pendiente ya abierto en `M8_SPEC.md` §9 sobre el auto-reset del
  Arduino UNO.
