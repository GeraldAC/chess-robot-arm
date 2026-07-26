#pragma once

// Mapeo de pines — variante AI-Thinker ESP32-CAM.
// ASUNCIÓN sin confirmar contra el hardware real (ver M1_SPEC.md §11):
// el BOM especifica el sensor (OV3660) pero no la variante de placa.
// Si tu placa no es AI-Thinker, este archivo debe reemplazarse por el
// mapeo correspondiente antes de compilar.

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
