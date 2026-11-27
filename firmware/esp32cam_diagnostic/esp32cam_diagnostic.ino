// Diagnostico local para ESP32-CAM formato AI Thinker / OV2640.
// UART0 115200. Comandos terminados en salto de linea: INFO, SNAP, REINIT.
// No inicia Wi-Fi y mantiene apagado el LED flash.

#include <Arduino.h>
#include "esp_camera.h"

#if !defined(CONFIG_IDF_TARGET_ESP32)
#error "Seleccionar la placa AI Thinker ESP32-CAM, no ESP32-S3."
#endif

bool cameraReady = false;
esp_err_t cameraError = ESP_OK;
uint32_t successfulFrames = 0;
uint32_t failedFrames = 0;
uint32_t initializationCount = 0;
char commandBuffer[16];
size_t commandLength = 0;

void printInfo() {
  sensor_t* sensor = cameraReady ? esp_camera_sensor_get() : nullptr;
  unsigned int pid = sensor ? sensor->id.PID : 0;
  Serial.printf(
    "INFO {\"firmware\":\"ruta-salud-camera-diag-v2\","
    "\"chip\":\"%s\",\"flash_bytes\":%u,\"psram_bytes\":%u,"
    "\"free_heap\":%u,\"camera_ready\":%s,\"camera_error\":%u,"
    "\"sensor_pid\":%u,\"wifi_enabled\":false,"
    "\"jpeg_buffer_bytes\":65536,\"framebuffer_count\":2,"
    "\"frames_ok\":%u,\"frames_failed\":%u,\"initializations\":%u}\n",
    ESP.getChipModel(), ESP.getFlashChipSize(), ESP.getPsramSize(),
    ESP.getFreeHeap(), cameraReady ? "true" : "false",
    static_cast<unsigned int>(cameraError), pid,
    successfulFrames, failedFrames, initializationCount
  );
}

void sendSnapshot() {
  if (!cameraReady) {
    Serial.printf("ERROR CAMERA_INIT %u\n", static_cast<unsigned int>(cameraError));
    return;
  }
  camera_fb_t* frame = esp_camera_fb_get();
  if (!frame) {
    ++failedFrames;
    Serial.println("ERROR NO_FRAME");
    return;
  }
  if (frame->format != PIXFORMAT_JPEG || frame->len < 4 ||
      frame->buf[0] != 0xff || frame->buf[1] != 0xd8 ||
      frame->buf[frame->len - 2] != 0xff || frame->buf[frame->len - 1] != 0xd9) {
    ++failedFrames;
    Serial.println("ERROR INVALID_JPEG");
    esp_camera_fb_return(frame);
    return;
  }
  Serial.printf("FRAME %u\n", static_cast<unsigned int>(frame->len));
  Serial.write(frame->buf, frame->len);
  Serial.print("\nEND_FRAME\n");
  Serial.flush();
  esp_camera_fb_return(frame);
  ++successfulFrames;
}

void initializeCamera() {
  if (cameraReady) esp_camera_deinit();
  cameraReady = false;
  ++initializationCount;
  if (!psramFound()) {
    cameraError = ESP_ERR_NO_MEM;
    return;
  }

  camera_config_t config = {};
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer = LEDC_TIMER_0;
  config.pin_d0 = 5;
  config.pin_d1 = 18;
  config.pin_d2 = 19;
  config.pin_d3 = 21;
  config.pin_d4 = 36;
  config.pin_d5 = 39;
  config.pin_d6 = 34;
  config.pin_d7 = 35;
  config.pin_xclk = 0;
  config.pin_pclk = 22;
  config.pin_vsync = 25;
  config.pin_href = 23;
  config.pin_sccb_sda = 26;
  config.pin_sccb_scl = 27;
  config.pin_pwdn = 32;
  config.pin_reset = -1;
  config.xclk_freq_hz = 20000000;
  config.pixel_format = PIXFORMAT_JPEG;
  config.frame_size = FRAMESIZE_QVGA;
  config.jpeg_quality = 12;
  // Core 3.3.12 permite reservar JPEG independientemente de la resolucion.
  // El calculo automatico anterior era 160*120/5 = 3840 bytes: insuficiente
  // para algunas escenas despues de ajustarse la exposicion automatica.
  config.jpeg_buffer_size = 64 * 1024;
  config.fb_count = 2;
  config.fb_location = CAMERA_FB_IN_PSRAM;
  config.grab_mode = CAMERA_GRAB_LATEST;
  cameraError = esp_camera_init(&config);
  cameraReady = cameraError == ESP_OK;
  if (cameraReady) delay(800);  // Permitir ajuste automatico de exposicion.
}

void setup() {
  Serial.setTxBufferSize(1024);
  Serial.begin(115200);
  Serial.setDebugOutput(false);
  pinMode(4, OUTPUT);
  digitalWrite(4, LOW);
  initializeCamera();
  Serial.println("CAMERA_DIAG_V2");
  printInfo();
}

void loop() {
  while (Serial.available()) {
    char next = static_cast<char>(Serial.read());
    if (next == '\r') continue;
    if (next == '\n') {
      commandBuffer[commandLength] = '\0';
      if (strcmp(commandBuffer, "INFO") == 0) printInfo();
      else if (strcmp(commandBuffer, "SNAP") == 0) sendSnapshot();
      else if (strcmp(commandBuffer, "REINIT") == 0) {
        initializeCamera();
        printInfo();
      }
      else Serial.println("ERROR UNKNOWN_COMMAND");
      commandLength = 0;
    } else if (commandLength < sizeof(commandBuffer) - 1) {
      commandBuffer[commandLength++] = next;
    } else {
      commandLength = 0;
    }
  }
  delay(1);
}
