/*
 * chess_capture_esp32cam.ino
 *
 * Firmware de referencia para M1 (Captura de imagen).
 * Ver M1_SPEC.md para el diseño completo y las decisiones tomadas.
 *
 * Responsabilidad única: ante GET /capture, devolver un frame JPEG
 * fresco de la cámara. Sin streaming, sin autenticación, sin más
 * endpoints (v1).
 *
 * Board: "AI Thinker ESP32-CAM" (Arduino IDE).
 * Partition scheme: "Huge APP (3MB No OTA/1MB SPIFFS)". PSRAM: habilitada.
 * Setup completo en M1_SPEC.md §8.
 */

#include "esp_camera.h"
#include <WiFi.h>
#include <WebServer.h>

#include "camera_pins.h"
#include "capture_config.h"
#include "wifi_config.h"   // no versionado — copiar desde wifi_config.h.example

WebServer server(80);

// ---------------------------------------------------------------------
// Cámara
// ---------------------------------------------------------------------

bool initCamera() {
  camera_config_t config;
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer   = LEDC_TIMER_0;
  config.pin_d0       = Y2_GPIO_NUM;
  config.pin_d1       = Y3_GPIO_NUM;
  config.pin_d2       = Y4_GPIO_NUM;
  config.pin_d3       = Y5_GPIO_NUM;
  config.pin_d4       = Y6_GPIO_NUM;
  config.pin_d5       = Y7_GPIO_NUM;
  config.pin_d6       = Y8_GPIO_NUM;
  config.pin_d7       = Y9_GPIO_NUM;
  config.pin_xclk     = XCLK_GPIO_NUM;
  config.pin_pclk     = PCLK_GPIO_NUM;
  config.pin_vsync    = VSYNC_GPIO_NUM;
  config.pin_href     = HREF_GPIO_NUM;
  config.pin_sscb_sda = SIOD_GPIO_NUM;
  config.pin_sscb_scl = SIOC_GPIO_NUM;
  config.pin_pwdn      = PWDN_GPIO_NUM;
  config.pin_reset     = RESET_GPIO_NUM;
  config.xclk_freq_hz  = 20000000;
  config.pixel_format  = PIXFORMAT_JPEG;

  // Un solo buffer: no hace falta doble buffer sin streaming continuo
  // (M1_SPEC.md §3, "Buffering").
  if (psramFound()) {
    config.frame_size   = FRAME_SIZE;
    config.jpeg_quality = JPEG_QUALITY;
    config.fb_count      = 1;
    config.grab_mode     = CAMERA_GRAB_LATEST;
  } else {
    // Sin PSRAM no hay margen para UXGA — degradar a algo utilizable
    // en vez de fallar directamente.
    Serial.println("[WARN] PSRAM no detectada, degradando a SVGA.");
    config.frame_size   = FRAMESIZE_SVGA;
    config.jpeg_quality = 8;
    config.fb_count      = 1;
  }

  esp_err_t err = esp_camera_init(&config);
  if (err != ESP_OK) {
    Serial.printf("[ERROR] esp_camera_init falló: 0x%x\n", err);
    return false;
  }

  sensor_t * s = esp_camera_sensor_get();
  if (s != NULL) {
    // Configuración para rotar la imagen 180 grados (Inversión vertical y espejo horizontal):
    s->set_vflip(s, 1);
    //s->set_hmirror(s, 1);
  }

  return true;
}

// ---------------------------------------------------------------------
// WiFi
// ---------------------------------------------------------------------

void connectWiFi() {
  WiFi.mode(WIFI_STA);

#if USE_STATIC_IP
  IPAddress local_ip(STATIC_IP);
  IPAddress gateway(GATEWAY_IP);
  IPAddress subnet(SUBNET_MASK);
  WiFi.config(local_ip, gateway, subnet);
#endif

  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  Serial.print("Conectando a WiFi");

  unsigned long start = millis();
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
    if (millis() - start > WIFI_CONNECT_TIMEOUT_MS) {
      Serial.println("\n[WARN] Timeout conectando, reintentando...");
      start = millis();
    }
  }

  Serial.println();
  Serial.print("Conectado. IP: ");
  Serial.println(WiFi.localIP());
}

// Reconexión no bloqueante — se llama desde loop() (M1_SPEC.md §3)
unsigned long lastWifiCheck = 0;

void maybeReconnectWiFi() {
  if (millis() - lastWifiCheck < WIFI_RETRY_INTERVAL_MS) {
    return;
  }
  lastWifiCheck = millis();

  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[WARN] WiFi desconectada, reintentando...");
    connectWiFi();
  }
}

// ---------------------------------------------------------------------
// HTTP handlers
// ---------------------------------------------------------------------

void handleCapture() {
  camera_fb_t *fb = esp_camera_fb_get();

  if (!fb) {
    // Fallo de captura en el sensor — contrato definido en
    // M1_SPEC.md §4 ("Response — fallo de captura").
    Serial.println("[ERROR] esp_camera_fb_get devolvió NULL");
    server.send(503, "text/plain", "capture failed");
    return;
  }

  server.setContentLength(fb->len);
  server.send(200, "image/jpeg", "");
  WiFiClient client = server.client();
  client.write(fb->buf, fb->len);

  // Crítico: liberar siempre el buffer, o el sensor se queda sin
  // memoria disponible tras pocos requests (M1_SPEC.md §5.5).
  esp_camera_fb_return(fb);
}

// ---------------------------------------------------------------------
// setup / loop
// ---------------------------------------------------------------------

void setup() {
  Serial.begin(115200);
  Serial.println();

  if (!initCamera()) {
    Serial.println("[FATAL] No se pudo inicializar la cámara. "
                    "El servidor HTTP igual arranca; /capture "
                    "devolverá 503 hasta resolverlo.");
  }

  connectWiFi();

  server.on("/capture", HTTP_GET, handleCapture);
  server.begin();
  Serial.println("Servidor HTTP listo. Endpoint: GET /capture");
}

void loop() {
  server.handleClient();
  maybeReconnectWiFi();
}
