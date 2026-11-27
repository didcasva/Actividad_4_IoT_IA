// ESP32-CAM / AI Thinker: JPEG por HTTP en la red local.
// OV2640 a resolucion maxima, JPEG con minima compresion y buffers en PSRAM.
#include <Arduino.h>
#include <WiFi.h>
#include <WebServer.h>
#include <ESPmDNS.h>
#include <Preferences.h>
#include <atomic>
#include <lwip/sockets.h>
#include <errno.h>
#include "esp_camera.h"
#include "esp_system.h"
#include "credentials.h"
#include "CameraPage.h"
#include <RutaSaludLink.h>
#include "link_keys.h"
#include "AmpouleModel.h"

SET_LOOP_TASK_STACK_SIZE(16384);

#if !defined(CONFIG_IDF_TARGET_ESP32)
#error "Este programa es para AI Thinker ESP32-CAM, no ESP32-S3."
#endif

WebServer server(80);
constexpr unsigned PHOTO_WIDTH = 1600, PHOTO_HEIGHT = 1200;
unsigned jpegQuality = 8;
unsigned cameraClockMHz = 10;
bool qualitySaved = false;
uint32_t qualityValidFrames = 0, qualityFailures = 0;
uint32_t lastFrameBytes = 0, lastFrameGetUs = 0;
unsigned lastFrameError = 0; // 1=sin frame, 2=JPEG/formato invalido.
constexpr unsigned JPEG_BUFFER_BYTES = 1536 * 1024;
constexpr uint32_t HTTP_IMAGE_BUDGET_MS = 60000;
RutaSalud::ReliableLink radioLink(true);
bool cameraReady = false;
bool httpStarted = false;
bool wifiWasConnected = false;
esp_err_t cameraError = ESP_OK;
uint32_t framesOk = 0, framesFailed = 0, initializations = 0;
uint32_t wifiConnections = 0, lastWifiAttempt = 0;
std::atomic<uint32_t> disconnectReason{0};
char bootId[17];
char serialCommand[16];
size_t serialLength = 0;
camera_fb_t *inferenceFrame = nullptr;
uint32_t cameraInitAttempts = 0;

String statusJson() {
  sensor_t* sensor = cameraReady ? esp_camera_sensor_get() : nullptr;
  const bool connected = WiFi.status() == WL_CONNECTED;
  String ip = connected ? WiFi.localIP().toString() : String("0.0.0.0");
  char data[1280];
  snprintf(data, sizeof(data),
    "{\"firmware\":\"ruta-salud-camera-wifi-v12-uxga-fomo-r3-f32-espnow\",\"device_code\":\"CAM01\","
    "\"boot_id\":\"%s\",\"chip\":\"%s\",\"flash_bytes\":%u,\"psram_bytes\":%u,"
    "\"free_heap\":%u,\"camera_ready\":%s,\"camera_error\":%u,\"sensor_pid\":%u,"
    "\"jpeg_buffer_bytes\":%u,\"framebuffer_count\":2,\"width\":%u,\"height\":%u,\"jpeg_quality\":%u,\"psram_free_bytes\":%u,"
    "\"wifi_enabled\":true,\"wifi_connected\":%s,\"wifi_status\":%u,\"ip\":\"%s\","
    "\"rssi_dbm\":%d,\"wifi_connections\":%u,\"last_disconnect_reason\":%u,"
    "\"frames_ok\":%u,\"frames_failed\":%u,\"initializations\":%u,"
    "\"uptime_ms\":%u,\"reset_reason\":%u}",
    bootId, ESP.getChipModel(), (unsigned int)ESP.getFlashChipSize(), (unsigned int)ESP.getPsramSize(),
    (unsigned int)ESP.getFreeHeap(), cameraReady ? "true" : "false", (unsigned int)cameraError,
    sensor ? (unsigned int)sensor->id.PID : 0,
    JPEG_BUFFER_BYTES, PHOTO_WIDTH, PHOTO_HEIGHT, jpegQuality, (unsigned int)ESP.getFreePsram(),
    connected ? "true" : "false", (unsigned int)WiFi.status(), ip.c_str(),
    connected ? WiFi.RSSI() : 0, (unsigned int)wifiConnections, (unsigned int)disconnectReason.load(),
    (unsigned int)framesOk, (unsigned int)framesFailed, (unsigned int)initializations,
    (unsigned int)millis(), (unsigned int)esp_reset_reason());
  String result(data);
  result.remove(result.length()-1);
  result += ",\"quality_saved\":" + String(qualitySaved ? "true" : "false");
  result += ",\"xclk_mhz\":" + String(cameraClockMHz);
  result += ",\"quality_valid_frames\":" + String(qualityValidFrames);
  result += ",\"quality_failures\":" + String(qualityFailures);
  result += ",\"last_frame_error\":" + String(lastFrameError);
  result += ",\"last_frame_bytes\":" + String(lastFrameBytes);
  result += ",\"last_frame_get_us\":" + String(lastFrameGetUs);
  result += ",\"camera_init_attempts\":" + String(cameraInitAttempts);
  result += ",\"model_ready\":" + String(AmpouleModel::ready() ? "true" : "false");
  result += ",\"model\":" + AmpouleModel::statusJson();
  result += ",\"espnow\":" + radioLink.statusJson() + "}";
  return result;
}

void printInfo() { Serial.printf("INFO %s\n", statusJson().c_str()); }

void initializeCamera() {
  if (cameraReady) esp_camera_deinit();
  cameraReady = false;
  ++initializations;
  qualityValidFrames = qualityFailures = 0;
  lastFrameError = lastFrameBytes = lastFrameGetUs = 0;
  if (!psramFound()) { cameraError = ESP_ERR_NO_MEM; return; }
  camera_config_t config = {};
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer = LEDC_TIMER_0;
  config.pin_d0 = 5; config.pin_d1 = 18; config.pin_d2 = 19; config.pin_d3 = 21;
  config.pin_d4 = 36; config.pin_d5 = 39; config.pin_d6 = 34; config.pin_d7 = 35;
  config.pin_xclk = 0; config.pin_pclk = 22; config.pin_vsync = 25; config.pin_href = 23;
  config.pin_sccb_sda = 26; config.pin_sccb_scl = 27;
  config.pin_pwdn = 32; config.pin_reset = -1;
  // Inicializar el transporte siempre igual; aplicar luego el perfil del sensor.
  // Iniciar directamente a 10 MHz no reprodujo el perfil validado en caliente.
  config.xclk_freq_hz = 20000000;
  config.pixel_format = PIXFORMAT_JPEG;
  config.frame_size = FRAMESIZE_UXGA;
  config.jpeg_quality = 6;
  config.jpeg_buffer_size = JPEG_BUFFER_BYTES;
  config.fb_count = 2;
  config.fb_location = CAMERA_FB_IN_PSRAM;
  config.grab_mode = CAMERA_GRAB_LATEST;
  // Give the shared supply time to settle; retain the actual probe error if all attempts fail.
  delay(300);
  for (unsigned attempt = 0; attempt < 3; ++attempt) {
    ++cameraInitAttempts;
    cameraError = esp_camera_init(&config);
    if (cameraError == ESP_OK || cameraError != ESP_ERR_NOT_SUPPORTED) break;
    delay(300);
  }
  cameraReady = cameraError == ESP_OK;
  if (cameraReady) {
    delay(800);
    sensor_t *sensor = esp_camera_sensor_get();
    int adjusted = sensor ? sensor->set_quality(sensor, jpegQuality) : -1;
    if (!adjusted && cameraClockMHz != 20) adjusted = sensor->set_xclk(sensor, LEDC_TIMER_0, cameraClockMHz);
    if (adjusted) { cameraError = ESP_FAIL; cameraReady = false; return; }
    delay(200);
    for (unsigned i = 0; i < 2; ++i) {
      camera_fb_t *transition = esp_camera_fb_get();
      if (transition) esp_camera_fb_return(transition);
    }
  }
}

camera_fb_t* takeFrame() {
  if (!cameraReady) { ++framesFailed; return nullptr; }
  uint32_t frameStarted = micros();
  camera_fb_t* frame = esp_camera_fb_get();
  lastFrameGetUs = micros()-frameStarted;
  lastFrameBytes = frame ? frame->len : 0;
  if (!frame) { ++framesFailed; ++qualityFailures; lastFrameError = 1; return nullptr; }
  if (frame->format != PIXFORMAT_JPEG || frame->len < 4 ||
      frame->buf[0] != 0xff || frame->buf[1] != 0xd8 ||
      frame->buf[frame->len-2] != 0xff || frame->buf[frame->len-1] != 0xd9) {
    ++framesFailed;
    ++qualityFailures;
    lastFrameError = 2;
    esp_camera_fb_return(frame);
    return nullptr;
  }
  lastFrameError = 0;
  ++qualityValidFrames;
  return frame;
}

void noCache() {
  server.client().setNoDelay(true);
  server.client().setConnectionTimeout(3000);
  server.sendHeader("Cache-Control", "no-store, max-age=0");
  server.sendHeader("X-Content-Type-Options", "nosniff");
}

void handleCapture() {
  camera_fb_t* frame = takeFrame();
  noCache();
  if (!frame) { server.send(503, "application/json", "{\"error\":\"capture_failed\"}"); return; }
  if (server.arg("download") == "1") server.sendHeader("Content-Disposition", "attachment; filename=\"ruta-salud-camara.jpg\"");
  server.sendHeader("X-Capture-Number", String(framesOk + 1));
  server.setContentLength(frame->len);
  server.send(200, "image/jpeg", "");
  NetworkClient& client = server.client();
  const int socket = client.fd();
  size_t sent = 0;
  uint32_t started = millis();
  while (sent < frame->len && socket >= 0 && client.connected() && millis() - started < HTTP_IMAGE_BUDGET_MS) {
    // NetworkClient::write reintenta internamente y puede retener el loop.
    // Un envio no bloqueante permite aplicar el limite global a cada bloque.
    size_t count = min(size_t(1024), frame->len - sent);
    int written = ::send(socket, frame->buf + sent, count, MSG_DONTWAIT);
    if (written > 0) sent += size_t(written);
    else if (written < 0 && errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR) break;
    delay(1);
  }
  if (sent == frame->len) ++framesOk;
  else {
    ++framesFailed;
    ++qualityFailures;
    Serial.printf("HTTP_SEND_INCOMPLETE %u/%u after %u ms\n", (unsigned int)sent, (unsigned int)frame->len, (unsigned int)(millis() - started));
    client.stop();
  }
  esp_camera_fb_return(frame);
}

void handleQuality() {
  if (!server.hasArg("value")) { server.send(400, "application/json", "{\"error\":\"missing_value\"}"); return; }
  String value = server.arg("value");
  bool valid = value.length() > 0 && value.length() <= 2;
  for (unsigned i = 0; i < value.length(); ++i) valid &= value[i] >= '0' && value[i] <= '9';
  int parsed = value.toInt();
  if (!valid || parsed < 0 || parsed > 63) { server.send(400, "application/json", "{\"error\":\"quality_0_to_63\"}"); return; }
  unsigned targetClock = cameraClockMHz;
  if (server.hasArg("clock_mhz")) {
    String clock = server.arg("clock_mhz");
    if (clock != "10" && clock != "20") { server.send(400, "application/json", "{\"error\":\"clock_10_or_20\"}"); return; }
    targetClock = unsigned(clock.toInt());
  }
  sensor_t *sensor = cameraReady ? esp_camera_sensor_get() : nullptr;
  if (!sensor) { server.send(503, "application/json", "{\"error\":\"camera_not_ready\"}"); return; }
  int applied = sensor->set_quality(sensor, parsed);
  if (!applied && targetClock != cameraClockMHz) applied = sensor->set_xclk(sensor, LEDC_TIMER_0, targetClock);
  if (applied) { server.send(500, "application/json", "{\"error\":\"quality_apply_failed\"}"); return; }
  jpegQuality = unsigned(parsed);
  cameraClockMHz = targetClock;
  qualitySaved = false;
  // Descartar los buffers de transicion, sin desmontar el controlador/SCCB.
  delay(200);
  for (unsigned i = 0; i < 2; ++i) {
    camera_fb_t *transition = esp_camera_fb_get();
    if (transition) esp_camera_fb_return(transition);
  }
  qualityValidFrames = qualityFailures = 0;
  lastFrameError = lastFrameBytes = lastFrameGetUs = 0;
  noCache();
  server.send(cameraReady ? 200 : 503, "application/json", statusJson());
}

void handleSaveQuality() {
  noCache();
  if (!cameraReady || qualityValidFrames < 3 || qualityFailures) {
    server.send(409, "application/json", "{\"error\":\"three_valid_frames_required_without_failures\"}"); return;
  }
  Preferences settings;
  bool saved = settings.begin("ruta-cam", false);
  if (saved) { saved = settings.putUInt("profile", jpegQuality | (cameraClockMHz << 8)) == sizeof(uint32_t); settings.end(); }
  qualitySaved = saved;
  server.send(saved ? 200 : 500, "application/json", statusJson());
}

void publishInference() {
  auto &observation = AmpouleModel::observation();
  RutaSalud::Packet packet;
  packet.type = RutaSalud::Message::Detection;
  packet.frameId = observation.frameId;
  packet.width = AmpouleModel::INPUT_SIZE; packet.height = AmpouleModel::INPUT_SIZE;
  packet.inferenceUs = observation.inferenceUs;
  packet.status = observation.valid ? (observation.count ? 0 : 1) : 2;
  if (observation.valid && observation.count) {
    unsigned best = 0;
    for (unsigned i = 1; i < observation.count; ++i)
      if (observation.boxes[i].confidence > observation.boxes[best].confidence) best = i;
    packet.label = static_cast<RutaSalud::Ampoule>(observation.boxes[best].label);
    packet.confidencePermille = uint16_t(roundf(observation.boxes[best].confidence * 1000.0f));
  }
  observation.radioSequence = radioLink.enqueue(packet);
}

void handleInfer() {
  noCache();
  if (!AmpouleModel::ready()) { server.send(503, "application/json", "{\"error\":\"model_not_ready\"}"); return; }
  if (inferenceFrame) { esp_camera_fb_return(inferenceFrame); inferenceFrame = nullptr; }
  camera_fb_t *frame = takeFrame();
  bool valid = AmpouleModel::analyze(frame, frame ? ++framesOk : 0);
  if (valid) inferenceFrame = frame;
  else if (frame) esp_camera_fb_return(frame);
  publishInference();
  server.send(valid ? 200 : 503, "application/json", AmpouleModel::resultJson(bootId));
}

bool sendBytes(const uint8_t *data, size_t length) {
  auto &client = server.client();
  size_t sent = 0;
  uint32_t started = millis();
  while (sent < length && client.connected() && millis() - started < HTTP_IMAGE_BUDGET_MS) {
    int count = ::send(client.fd(), data + sent, min(size_t(1024), length - sent), MSG_DONTWAIT);
    if (count > 0) sent += size_t(count);
    else if (count < 0 && errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR) break;
    delay(1);
  }
  if (sent != length) client.stop();
  return sent == length;
}

bool inferenceImageAvailable() {
  const auto &observation = AmpouleModel::observation();
  return inferenceFrame && observation.valid && server.hasArg("seq") &&
         server.arg("seq") == String(observation.sequence);
}

void handleInferenceFrame() {
  noCache();
  if (!inferenceImageAvailable()) { server.send(409, "application/json", "{\"error\":\"inference_frame_expired\"}"); return; }
  server.sendHeader("X-Inference-Sequence", String(AmpouleModel::observation().sequence));
  server.setContentLength(inferenceFrame->len); server.send(200, "image/jpeg", "");
  sendBytes(inferenceFrame->buf, inferenceFrame->len);
}

void handleInferenceInput() {
  noCache();
  if (!inferenceImageAvailable()) { server.send(409, "application/json", "{\"error\":\"inference_frame_expired\"}"); return; }
  size_t size = 0;
  uint8_t *bmp = AmpouleModel::makeInputBmp(size);
  if (!bmp) { server.send(503, "application/json", "{\"error\":\"input_preview_memory\"}"); return; }
  server.setContentLength(size); server.send(200, "image/bmp", "");
  sendBytes(bmp, size);
  free(bmp);
}

void serialSnapshot() {
  camera_fb_t* frame = takeFrame();
  if (!frame) { Serial.println("ERROR NO_FRAME"); return; }
  Serial.printf("FRAME %u\n", (unsigned int)frame->len);
  Serial.write(frame->buf, frame->len);
  Serial.print("\nEND_FRAME\n");
  Serial.flush();
  ++framesOk;
  esp_camera_fb_return(frame);
}

void handleSerial() {
  while (Serial.available()) {
    char next = (char)Serial.read();
    if (next == '\r') continue;
    if (next == '\n') {
      serialCommand[serialLength] = '\0';
      if (!strcmp(serialCommand, "INFO")) printInfo();
      else if (!strcmp(serialCommand, "SNAP")) serialSnapshot();
      else if (!strcmp(serialCommand, "REINIT")) { Serial.println("REBOOTING"); Serial.flush(); ESP.restart(); }
      else if (!strcmp(serialCommand, "WIFI")) { WiFi.reconnect(); Serial.println("WIFI_RETRY"); }
      else Serial.println("ERROR UNKNOWN_COMMAND");
      serialLength = 0;
    } else if (serialLength < sizeof(serialCommand)-1) serialCommand[serialLength++] = next;
    else serialLength = 0;
  }
}

void handleLinkCommands() {
  RutaSalud::Packet request;
  if (!radioLink.receive(request)) return;
  if (request.type != RutaSalud::Message::Capture) return;
  RutaSalud::Packet response;
  response.type = RutaSalud::Message::CaptureResult;
  response.replyBoot = request.boot;
  response.replySeq = request.seq;
  camera_fb_t *frame = takeFrame();
  if (frame) {
    response.frameId = ++framesOk;
    response.jpegBytes = frame->len;
    response.width = frame->width;
    response.height = frame->height;
    esp_camera_fb_return(frame);
  } else response.status = 1;
  // Confirma una captura real; no inventar una deteccion sin el modelo FOMO.
  radioLink.enqueue(response);
}

void setup() {
  Serial.setTxBufferSize(1024);
  Serial.begin(115200);
  Serial.setDebugOutput(false);
  snprintf(bootId, sizeof(bootId), "%08lx%08lx", (unsigned long)esp_random(), (unsigned long)esp_random());
  pinMode(4, OUTPUT); digitalWrite(4, LOW);
  Preferences settings;
  if (settings.begin("ruta-cam", true)) {
    unsigned stored = settings.getUInt("profile", 8 | (10 << 8));
    unsigned storedQuality = stored & 0xff, storedClock = stored >> 8;
    if (storedQuality <= 63 && (storedClock == 10 || storedClock == 20)) {
      jpegQuality = storedQuality; cameraClockMHz = storedClock; qualitySaved = settings.isKey("profile");
    }
    settings.end();
  }
  initializeCamera();
  if (cameraReady) AmpouleModel::begin();
  server.on("/", HTTP_GET, []() { noCache(); server.send_P(200, "text/html; charset=utf-8", CAMERA_PAGE); });
  server.on("/status", HTTP_GET, []() { noCache(); server.send(200, "application/json", statusJson()); });
  server.on("/health", HTTP_GET, []() { noCache(); server.send(cameraReady && WiFi.status() == WL_CONNECTED ? 200 : 503, "application/json", statusJson()); });
  server.on("/capture", HTTP_GET, handleCapture);
  server.on("/infer", HTTP_POST, handleInfer);
  server.on("/inference/status", HTTP_GET, []() { noCache(); server.send(200, "application/json", AmpouleModel::resultJson(bootId)); });
  server.on("/inference/frame.jpg", HTTP_GET, handleInferenceFrame);
  server.on("/inference/input.bmp", HTTP_GET, handleInferenceInput);
  server.on("/quality", HTTP_POST, handleQuality);
  server.on("/quality/save", HTTP_POST, handleSaveQuality);
  server.on("/link/status", HTTP_GET, []() { noCache(); server.send(200, "application/json", radioLink.statusJson()); });
  server.on("/favicon.ico", HTTP_GET, []() { server.send(204, "text/plain", ""); });
  server.onNotFound([]() { noCache(); server.send(404, "application/json", "{\"error\":\"not_found\"}"); });
  WiFi.persistent(false);
  WiFi.setHostname("ruta-salud-cam");
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.onEvent([](WiFiEvent_t event, WiFiEventInfo_t info) {
    if (event == ARDUINO_EVENT_WIFI_STA_DISCONNECTED) disconnectReason.store(info.wifi_sta_disconnected.reason);
  });
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  // El ejemplo oficial CameraWebServer evita el ahorro de energia durante
  // transferencias de imagenes para reducir pausas en el enlace Wi-Fi.
  WiFi.setSleep(false);
  radioLink.begin(LINK_PMK, LINK_LMK);
  lastWifiAttempt = millis();
  Serial.println("CAMERA_WIFI_V12_FOMO_R3_F32_ESPNOW");
  printInfo();
}

void loop() {
  const bool connected = WiFi.status() == WL_CONNECTED;
  if (connected && !wifiWasConnected) {
    ++wifiConnections;
    server.begin(); httpStarted = true;
    if (MDNS.begin("ruta-salud-cam")) MDNS.addService("http", "tcp", 80);
    printInfo();
  } else if (!connected && wifiWasConnected) {
    server.close(); httpStarted = false; MDNS.end();
    printInfo();
  }
  wifiWasConnected = connected;
  if (!connected && millis() - lastWifiAttempt >= 30000) {
    lastWifiAttempt = millis();
    WiFi.reconnect();
  }
  handleLinkCommands();
  if (connected && httpStarted) server.handleClient();
  handleSerial();
  delay(1);
}
