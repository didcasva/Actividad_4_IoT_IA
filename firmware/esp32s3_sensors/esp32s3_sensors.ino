// Adquisicion local + ESP-NOW; medir no depende de la conexion de red.
// ESP32-S3: Hardware CDC and JTAG, CDC On Boot Enabled, flash 16 MB.
#include <Arduino.h>
#include <Wire.h>
#include <esp_random.h>
#include <esp_system.h>
#include <esp_timer.h>
#include "BoundedDHT.h"
#include "SensorState.h"
#include "MotionModel.h"
#include "EnvironmentModel.h"
#include "AwsTelemetry.h"
#include "McpServer.h"
#include "AlarmState.h"
#include <ArduinoJson.h>
#include <WiFi.h>
#include <RutaSaludLink.h>
#include "credentials.h"
#include "link_keys.h"

#if !defined(CONFIG_IDF_TARGET_ESP32S3) || ARDUINO_USB_MODE != 1 || !ARDUINO_USB_CDC_ON_BOOT
#error "Usar ESP32-S3 con Hardware CDC y CDC On Boot Enabled."
#endif

constexpr char FIRMWARE[] = "ruta-salud-sensors-v10-mcp-alarms-ampoule-r3-f32-espnow";
constexpr int SDA_PIN = 8;
constexpr int SCL_PIN = 9;
constexpr int DHT_PIN = 4;
constexpr uint32_t SAMPLE_HZ = 100;
constexpr uint32_t DHT_INTERVAL_MS = 2500;
constexpr float ACCEL_SCALE = 9.80665f / 16384.0f;
constexpr float GYRO_SCALE = (PI / 180.0f) / 131.0f;

SensorState state;
portMUX_TYPE stateMux = portMUX_INITIALIZER_UNLOCKED;
QueueHandle_t samples;
BoundedDHT dht(DHT_PIN, DHT11);
uint32_t bootId;
bool tasksOk = false;
RutaSalud::ReliableLink radioLink(false);
uint32_t lastWifiAttempt = 0;

bool readRegisters(uint8_t address, uint8_t reg, uint8_t *data, size_t count) {
  Wire.beginTransmission(address);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(address, count, true) != count) {
    while (Wire.available()) Wire.read();
    return false;
  }
  for (size_t i = 0; i < count; ++i) data[i] = Wire.read();
  return true;
}

bool writeRegister(uint8_t address, uint8_t reg, uint8_t value) {
  Wire.beginTransmission(address);
  Wire.write(reg);
  Wire.write(value);
  return Wire.endTransmission(true) == 0;
}

bool initializeMpu(uint8_t &address, uint8_t &identity) {
  bool found = false;
  for (uint8_t candidate : {uint8_t(0x68), uint8_t(0x69)}) {
    uint8_t id = 0;
    if (readRegisters(candidate, 0x75, &id, 1)) {
      address = candidate;
      identity = id;
      if (id == 0x68) { found = true; break; }
    }
  }
  if (!found || !writeRegister(address, 0x6B, 0x80)) return false;
  delay(100);
  if (!writeRegister(address, 0x6B, 0x01)) return false;
  delay(100); // PLL y sensores estabilizados antes de tomar datos.
  // Reg. map InvenSense Rev 4.2: 200 Hz internos; lectura nominal de 100 Hz.
  const uint8_t registers[] = {0x6C, 0x19, 0x1A, 0x1B, 0x1C};
  const uint8_t values[] = {0, 4, 3, 0, 0}; // DLPF 44/42 Hz (accel/gyro), +/-250 dps, +/-2g.
  for (size_t i = 0; i < sizeof(registers); ++i) {
    uint8_t readback = 0;
    if (!writeRegister(address, registers[i], values[i]) ||
        !readRegisters(address, registers[i], &readback, 1) || readback != values[i]) return false;
  }
  uint8_t power = 0;
  return readRegisters(address, 0x6B, &power, 1) && power == 1;
}

int16_t signedWord(const uint8_t *data) {
  return int16_t((uint16_t(data[0]) << 8) | data[1]);
}

void imuTask(void *) {
  // I2C y sus interrupciones se inicializan en core 0; DHT usa core 1.
  const bool wireOk = Wire.begin(SDA_PIN, SCL_PIN, 400000);
  Wire.setTimeOut(20);
  uint8_t address = 0, identity = 0;
  bool ready = false;
  uint32_t seq = 0;
  int64_t previousUs = 0;
  TickType_t next = xTaskGetTickCount();
  for (;;) {
    if (!ready) {
      ready = wireOk && initializeMpu(address, identity);
      portENTER_CRITICAL(&stateMux);
      state.imuReady = ready;
      state.address = address;
      state.whoAmI = identity;
      if (!ready) ++state.initErrors;
      portEXIT_CRITICAL(&stateMux);
      if (!ready) { vTaskDelay(pdMS_TO_TICKS(1000)); continue; }
      next = xTaskGetTickCount();
    }
    uint8_t raw[14];
    ImuSample sample;
    sample.timeUs = esp_timer_get_time();
    bool ok = readRegisters(address, 0x3B, raw, sizeof(raw));
    bool clipped = false;
    if (ok) {
      sample.seq = ++seq;
      for (unsigned axis = 0; axis < 3; ++axis) {
        int16_t accel = signedWord(raw + axis * 2);
        int16_t gyro = signedWord(raw + 8 + axis * 2);
        sample.accel[axis] = accel * ACCEL_SCALE;
        sample.gyro[axis] = gyro * GYRO_SCALE;
        clipped |= abs(int(accel)) >= 32760 || abs(int(gyro)) >= 32760;
      }
      sample.dieTemperature = signedWord(raw + 6) / 340.0f + 36.53f;
    }
    portENTER_CRITICAL(&stateMux);
    state.imuLastOk = ok;
    bool stream = state.streaming;
    if (ok) {
      if (previousUs) {
        uint32_t interval = uint32_t(sample.timeUs - previousUs);
        state.intervalMinUs = min(state.intervalMinUs, interval);
        state.intervalMaxUs = max(state.intervalMaxUs, interval);
        if (interval > 15000) ++state.longIntervals;
      }
      state.imu = sample;
      if (clipped) ++state.clippedSamples;
    } else {
      ++state.imuErrors;
      state.imuReady = false;
      ready = false;
    }
    portEXIT_CRITICAL(&stateMux);
    if (ok) {
      previousUs = sample.timeUs;
      MotionModel::feed(sample);
      if (stream && xQueueSend(samples, &sample, 0) != pdTRUE) {
        portENTER_CRITICAL(&stateMux);
        ++state.queueDrops;
        portEXIT_CRITICAL(&stateMux);
      }
    }
    // No restar micros() a un unsigned: una lectura tardia no causa una pausa enorme.
    if (xTaskDelayUntil(&next, pdMS_TO_TICKS(1000 / SAMPLE_HZ)) == pdFALSE)
      next = xTaskGetTickCount();
  }
}

void dhtTask(void *) {
  dht.begin();
  vTaskDelay(pdMS_TO_TICKS(1500));
  TickType_t next = xTaskGetTickCount();
  for (;;) {
    float temperature = 0, humidity = 0;
    bool ok = dht.read(temperature, humidity) && isfinite(temperature) &&
              isfinite(humidity) && temperature >= 0 && temperature <= 50 &&
              humidity >= 0 && humidity <= 100;
    int64_t now = esp_timer_get_time();
    portENTER_CRITICAL(&stateMux);
    ++state.dhtAttempts;
    state.dhtAttemptUs = now;
    state.dhtLastOk = ok;
    if (ok) {
      ++state.dhtOk;
      state.temperature = temperature;
      state.humidity = humidity;
      state.dhtTimeUs = now;
    } else ++state.dhtErrors;
    const uint32_t readId = state.dhtOk;
    portEXIT_CRITICAL(&stateMux);
    EnvironmentModel::observe(ok, temperature, humidity, now, readId);
    xTaskDelayUntil(&next, pdMS_TO_TICKS(DHT_INTERVAL_MS));
  }
}

SensorState snapshot() {
  portENTER_CRITICAL(&stateMux);
  SensorState copy = state;
  portEXIT_CRITICAL(&stateMux);
  return copy;
}

void sendLine(const char *line) {
  size_t length = strlen(line);
  if (Serial.availableForWrite() < int(length + 1) ||
      Serial.write(reinterpret_cast<const uint8_t *>(line), length) != length ||
      Serial.write('\n') != 1) {
    portENTER_CRITICAL(&stateMux);
    ++state.usbDrops;
    portEXIT_CRITICAL(&stateMux);
  }
}

String imageStatusJson(int64_t epochMs = 0) {
  const int64_t now = esp_timer_get_time();
  const RutaSalud::LinkStats link = radioLink.snapshot();
  const auto &packet = link.detection;
  const int64_t ageMs = link.detectionRxUs ? (now-link.detectionRxUs)/1000 : -1;
  const bool fresh = packet.seq && packet.boot == link.peerBoot && ageMs >= 0 && ageMs < 120000;
  // Status 1 is a successful inference with no objects; only status 2 is an inference error.
  const bool valid = fresh && (packet.status == 0 || packet.status == 1);
  JsonDocument image;
  image["valid"] = valid;
  image["fresh"] = fresh;
  image["label"] = !valid ? "unavailable" : packet.label == RutaSalud::Ampoule::Ampolla ? "Ampolla" :
    packet.label == RutaSalud::Ampoule::AmpollaRota ? "Ampolla_rota" : "sin_detecciones";
  image["confidence"] = packet.confidencePermille/1000.0f;
  image["status"] = packet.status;
  image["model_version"] = 6;
  image["project_id"] = 1174166;
  image["impulse_id"] = 5;
  image["deployment_version"] = 2;
  image["precision"] = "float32";
  image["frame_id"] = packet.frameId;
  image["radio_seq"] = packet.seq;
  image["radio_boot_id"] = packet.boot;
  image["inference_us"] = packet.inferenceUs;
  image["age_ms"] = ageMs;
  if (epochMs && link.detectionRxUs) image["received_at_ms"] = epochMs-ageMs;
  String result;
  serializeJson(image,result);
  return result;
}

String buildTelemetry(uint32_t sequence, int64_t epochMs) {
  const SensorState s = snapshot();
  const int64_t now = esp_timer_get_time();
  if (!s.dhtLastOk || !s.dhtOk || now-s.dhtTimeUs > 3000000) return "";
  JsonDocument environment, motion, payload;
  if (deserializeJson(environment,EnvironmentModel::statusJson()) ||
      deserializeJson(motion,MotionModel::statusJson())) return "";
  if (environment["source_read_id"].as<uint32_t>() != s.dhtOk) return "";
  char boot[12], event[36];
  snprintf(boot,sizeof(boot),"%08lx",(unsigned long)bootId);
  snprintf(event,sizeof(event),"%s-%lu",boot,(unsigned long)sequence);
  payload["schema_version"] = 4;
  payload["device_id"] = AwsTelemetry::deviceId();
  payload["timestamp"] = epochMs/1000;
  payload["published_at_ms"] = epochMs;
  payload["event_id"] = event;
  payload["telemetry_seq"] = sequence;
  payload["boot_id"] = boot;
  payload["firmware"] = FIRMWARE;
  payload["uptime_ms"] = now/1000;
  payload["temperature"] = s.temperature;
  payload["humidity"] = s.humidity;
  payload["measured_at_ms"] = epochMs-(now-s.dhtTimeUs)/1000;
  payload["dht_read_id"] = s.dhtOk;
  JsonObject imu = payload["imu"].to<JsonObject>();
  imu["valid"] = s.imuReady && s.imuLastOk && now-s.imu.timeUs < 50000;
  imu["seq"] = s.imu.seq;
  imu["time_us"] = s.imu.timeUs;
  JsonArray accel = imu["accel_m_s2"].to<JsonArray>();
  JsonArray gyro = imu["gyro_rad_s"].to<JsonArray>();
  for (unsigned i=0;i<3;++i) { accel.add(s.imu.accel[i]); gyro.add(s.imu.gyro[i]); }
  JsonObject env = payload["environment"].to<JsonObject>();
  for (const char *key : {"valid","model_type","model_version","model_sha256","label","anomaly_score",
                         "threshold_squared","score_is_probability","source_read_id","time_us","age_ms","inference_us"})
    env[key] = environment[key];
  JsonObject move = payload["motion"].to<JsonObject>();
  for (const char *key : {"valid","project_id","deployment_version","training_round","variant","label","confidence",
                         "probabilities","first_seq","last_seq","last_time_us","age_ms","total_us"})
    move[key] = motion[key];
  JsonDocument image, alarms;
  if (deserializeJson(image,imageStatusJson(epochMs)) || deserializeJson(alarms,AlarmState::statusJson())) return "";
  payload["image"] = image.as<JsonObject>();
  payload["alarms"] = alarms.as<JsonObject>();
  String json;
  serializeJson(payload,json);
  return json;
}

String deviceStatusJson() {
  SensorState s = snapshot();
  int64_t now = esp_timer_get_time();
  char temp[24] = "null", humidity[24] = "null";
  if (s.dhtOk) {
    snprintf(temp, sizeof(temp), "%.2f", s.temperature);
    snprintf(humidity, sizeof(humidity), "%.2f", s.humidity);
  }
  char line[1800];
  snprintf(line, sizeof(line),
    "{\"firmware\":\"%s\",\"boot_id\":\"%08lx\",\"uptime_ms\":%llu,"
    "\"reset_reason\":%d,\"tasks_ok\":%s,\"sample_hz\":%lu,\"dht_interval_ms\":%lu,"
    "\"pins\":{\"sda\":%d,\"scl\":%d,\"dht\":%d},"
    "\"imu\":{\"ready\":%s,\"last_ok\":%s,\"address\":%u,\"who_am_i\":%u,"
    "\"seq\":%lu,\"time_us\":%lld,\"age_ms\":%lld,\"accel_m_s2\":[%.5f,%.5f,%.5f],"
    "\"gyro_rad_s\":[%.6f,%.6f,%.6f],\"die_temperature_c\":%.2f,"
    "\"read_errors\":%lu,\"init_errors\":%lu,\"interval_min_us\":%lu,\"interval_max_us\":%lu,"
    "\"intervals_over_15ms\":%lu,\"clipped_samples\":%lu},"
    "\"dht\":{\"has_value\":%s,\"last_ok\":%s,\"temperature_c\":%s,\"humidity_pct\":%s,"
    "\"time_us\":%lld,\"attempt_time_us\":%lld,\"age_ms\":%lld,\"attempts\":%lu,\"ok\":%lu,\"errors\":%lu},"
    "\"streaming\":%s,\"queue_drops\":%lu,\"usb_drops\":%lu}",
    FIRMWARE, (unsigned long)bootId, (unsigned long long)(now / 1000), int(esp_reset_reason()),
    tasksOk ? "true" : "false", (unsigned long)SAMPLE_HZ, (unsigned long)DHT_INTERVAL_MS,
    SDA_PIN, SCL_PIN, DHT_PIN, s.imuReady ? "true" : "false", s.imuLastOk ? "true" : "false",
    s.address, s.whoAmI, (unsigned long)s.imu.seq, (long long)s.imu.timeUs,
    s.imu.seq ? (long long)((now - s.imu.timeUs) / 1000) : -1LL,
    s.imu.accel[0], s.imu.accel[1], s.imu.accel[2], s.imu.gyro[0], s.imu.gyro[1], s.imu.gyro[2],
    s.imu.dieTemperature, (unsigned long)s.imuErrors, (unsigned long)s.initErrors,
    (unsigned long)(s.intervalMinUs == UINT32_MAX ? 0 : s.intervalMinUs), (unsigned long)s.intervalMaxUs,
    (unsigned long)s.longIntervals, (unsigned long)s.clippedSamples,
    s.dhtOk ? "true" : "false", s.dhtLastOk ? "true" : "false", temp, humidity,
    (long long)s.dhtTimeUs, (long long)s.dhtAttemptUs,
    s.dhtOk ? (long long)((now - s.dhtTimeUs) / 1000) : -1LL,
    (unsigned long)s.dhtAttempts, (unsigned long)s.dhtOk, (unsigned long)s.dhtErrors,
    s.streaming ? "true" : "false", (unsigned long)s.queueDrops, (unsigned long)s.usbDrops);
  String result(line);
  result.remove(result.length()-1);
  result += ",\"wifi_connected\":";
  result += WiFi.status() == WL_CONNECTED ? "true" : "false";
  result += ",\"ip\":\"" + WiFi.localIP().toString() + "\",\"espnow\":" + radioLink.statusJson();
  result += ",\"motion\":" + MotionModel::statusJson();
  result += ",\"environment\":" + EnvironmentModel::statusJson();
  result += ",\"aws\":" + AwsTelemetry::statusJson();
  result += ",\"mcp\":" + McpServer::statusJson();
  result += ",\"alarms\":" + AlarmState::statusJson() + "}";
  return result;
}

void printStatus() { sendLine(deviceStatusJson().c_str()); }

String readMcpTool(const char *tool) {
  if (!strcmp(tool,"get_alarm_state")) return AlarmState::statusJson();
  JsonDocument doc;
  char boot[12];
  snprintf(boot,sizeof(boot),"%08lx",(unsigned long)bootId);
  doc["boot_id"] = boot;
  doc["firmware"] = FIRMWARE;
  const int64_t now = esp_timer_get_time();
  doc["uptime_ms"] = now/1000;
  if (!strcmp(tool,"get_device_status")) {
    const SensorState s = snapshot();
    doc["tasks_ok"] = tasksOk;
    doc["reset_reason"] = int(esp_reset_reason());
    doc["wifi_connected"] = WiFi.status() == WL_CONNECTED;
    doc["ip"] = WiFi.localIP().toString();
    doc["free_heap"] = ESP.getFreeHeap();
    doc["minimum_free_heap"] = ESP.getMinFreeHeap();
    doc["sample_hz"] = SAMPLE_HZ;
    doc["imu_read_errors"] = s.imuErrors;
    doc["dht_read_errors"] = s.dhtErrors;
    doc["usb_drops"] = s.usbDrops;
    doc["queue_drops"] = s.queueDrops;
    JsonDocument aws, mcp;
    if (deserializeJson(aws,AwsTelemetry::statusJson()) || deserializeJson(mcp,McpServer::statusJson())) return "";
    doc["aws"] = aws.as<JsonObject>();
    doc["mcp"] = mcp.as<JsonObject>();
  } else if (!strcmp(tool,"get_sensor_readings")) {
    const SensorState s = snapshot();
    JsonObject d = doc["dht"].to<JsonObject>();
    d["valid"] = s.dhtLastOk && s.dhtOk && now-s.dhtTimeUs < 3000000;
    if (s.dhtOk) { d["temperature_c"] = s.temperature; d["humidity_pct"] = s.humidity; }
    else { d["temperature_c"] = nullptr; d["humidity_pct"] = nullptr; }
    d["read_id"] = s.dhtOk;
    d["age_ms"] = s.dhtOk ? (now-s.dhtTimeUs)/1000 : -1;
    JsonObject imu = doc["imu"].to<JsonObject>();
    imu["valid"] = s.imuReady && s.imuLastOk && s.imu.seq && now-s.imu.timeUs < 50000;
    imu["seq"] = s.imu.seq;
    imu["age_ms"] = s.imu.seq ? (now-s.imu.timeUs)/1000 : -1;
    JsonArray accel = imu["accel_m_s2"].to<JsonArray>(), gyro = imu["gyro_rad_s"].to<JsonArray>();
    for (unsigned i=0;i<3;++i) { accel.add(s.imu.accel[i]); gyro.add(s.imu.gyro[i]); }
  } else {
    JsonDocument env, motion, image;
    if (deserializeJson(env,EnvironmentModel::statusJson()) || deserializeJson(motion,MotionModel::statusJson()) ||
        deserializeJson(image,imageStatusJson())) return "";
    doc["environment"] = env.as<JsonObject>();
    doc["motion"] = motion.as<JsonObject>();
    doc["image"] = image.as<JsonObject>();
  }
  String result;
  serializeJson(doc,result);
  return result;
}

void command(const char *text) {
  if (!strcmp(text, "STATUS")) { printStatus(); return; }
  if (!strcmp(text, "MOTION STATUS")) { sendLine(MotionModel::statusJson().c_str()); return; }
  if (!strcmp(text, "ENV STATUS")) { sendLine(EnvironmentModel::statusJson().c_str()); return; }
  if (!strcmp(text, "AWS STATUS")) { sendLine(AwsTelemetry::statusJson().c_str()); return; }
  if (!strcmp(text, "AWS LAST")) { sendLine(AwsTelemetry::lastPayload().c_str()); return; }
  if (!strcmp(text, "MCP STATUS")) { sendLine(McpServer::statusJson().c_str()); return; }
  if (!strcmp(text, "ALARM STATUS")) { sendLine(AlarmState::statusJson().c_str()); return; }
  if (!strcmp(text, "LINK STATUS")) { sendLine(radioLink.statusJson().c_str()); return; }
  if (!strcmp(text, "LINK PING") || !strcmp(text, "LINK CAPTURE")) {
    RutaSalud::Packet request;
    request.type = !strcmp(text, "LINK PING") ? RutaSalud::Message::Ping : RutaSalud::Message::Capture;
    uint32_t seq = radioLink.enqueue(request);
    char response[192];
    snprintf(response, sizeof(response), "{\"event\":\"link_queued\",\"type\":%u,\"seq\":%lu,\"boot_id\":%lu}",
      unsigned(request.type), (unsigned long)seq, (unsigned long)radioLink.bootId());
    sendLine(response);
    return;
  }
  if (!samples) { sendLine("{\"error\":\"Sin memoria para adquisicion\"}"); return; }
  if (!strcmp(text, "STREAM ON")) {
    xQueueReset(samples);
    sendLine("seq,time_us,ax_m_s2,ay_m_s2,az_m_s2,gx_rad_s,gy_rad_s,gz_rad_s");
    portENTER_CRITICAL(&stateMux);
    state.streaming = true;
    portEXIT_CRITICAL(&stateMux);
  } else if (!strcmp(text, "STREAM OFF")) {
    portENTER_CRITICAL(&stateMux);
    state.streaming = false;
    portEXIT_CRITICAL(&stateMux);
    xQueueReset(samples);
    sendLine("{\"event\":\"stream_stopped\"}");
  } else sendLine("{\"error\":\"Comandos: STATUS, MOTION STATUS, ENV STATUS, STREAM ON/OFF, LINK STATUS/PING/CAPTURE\"}");
}

void setup() {
  Serial.begin(115200);
  Serial.setTxBufferSize(8192);
  Serial.setTxTimeoutMs(0);
  Serial.setDebugOutput(false);
  bootId = esp_random();
  AlarmState::begin(bootId);
  EnvironmentModel::begin();
  MotionModel::begin(); // Its failure is reported independently of sensor acquisition.
  samples = xQueueCreate(128, sizeof(ImuSample));
  if (samples) {
    BaseType_t imu = xTaskCreatePinnedToCore(imuTask, "mpu6050", 4096, nullptr, 2, nullptr, 0);
    BaseType_t environment = xTaskCreatePinnedToCore(dhtTask, "dht11", 3072, nullptr, 1, nullptr, 1);
    tasksOk = imu == pdPASS && environment == pdPASS;
  }
  WiFi.persistent(false);
  WiFi.setHostname("ruta-salud-s3");
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  WiFi.setSleep(false);
  radioLink.begin(LINK_PMK, LINK_LMK);
  lastWifiAttempt = millis();
  AwsTelemetry::begin(buildTelemetry);
  McpServer::begin(readMcpTool,FIRMWARE);
  // No esperar a Serial ni a una conexion de red para medir.
}

void loop() {
  static uint32_t lastAlarm = 0;
  if (millis()-lastAlarm >= 200) {
    lastAlarm = millis();
    AlarmState::observe(EnvironmentModel::statusJson(),MotionModel::statusJson(),imageStatusJson());
  }
  if (WiFi.status() != WL_CONNECTED && millis()-lastWifiAttempt >= 30000) {
    lastWifiAttempt = millis();
    WiFi.reconnect();
  }
  static char input[64];
  static size_t length = 0;
  static bool overflow = false;
  while (Serial.available()) {
    char value = Serial.read();
    if (value == '\n') {
      input[length] = 0;
      if (overflow) sendLine("{\"error\":\"Comando demasiado largo\"}");
      else if (length) command(input);
      length = 0;
      overflow = false;
    } else if (value != '\r') {
      if (length + 1 < sizeof(input)) input[length++] = value;
      else overflow = true;
    }
  }
  if (samples && snapshot().streaming) {
    ImuSample sample;
    // Procesamiento acotado: tambien atender comandos con el stream activo.
    for (unsigned count = 0; count < 16 && xQueueReceive(samples, &sample, 0) == pdTRUE; ++count) {
      char line[192];
      snprintf(line, sizeof(line), "%lu,%lld,%.5f,%.5f,%.5f,%.6f,%.6f,%.6f",
        (unsigned long)sample.seq, (long long)sample.timeUs,
        sample.accel[0], sample.accel[1], sample.accel[2], sample.gyro[0], sample.gyro[1], sample.gyro[2]);
      sendLine(line);
    }
  }
  delay(1);
}
