#include "AwsTelemetry.h"
#include "aws_device.h"
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <MQTTClient.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include <esp_timer.h>
#include <sys/time.h>

namespace AwsTelemetry {
namespace {
constexpr uint32_t PUBLISH_MS = 10000, CAMERA_MS = 30000;
portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
SemaphoreHandle_t payloadMutex = nullptr;
TaskHandle_t taskHandle = nullptr;
Builder makePayload = nullptr;
char acknowledgedPayload[4096] = {};
struct State {
  bool taskReady = false, clockReady = false, connected = false;
  uint32_t connectAttempts = 0, connections = 0, published = 0, errors = 0, buildErrors = 0;
  uint32_t lastSequence = 0, payloadBytes = 0, cameraRequests = 0, cameraOk = 0, cameraErrors = 0;
  int mqttError = 0, mqttReturnCode = 0, cameraHttp = 0;
  int64_t lastPublishEpochMs = 0;
} state;

int64_t epochMs() {
  timeval now;
  gettimeofday(&now,nullptr);
  return int64_t(now.tv_sec)*1000+now.tv_usec/1000;
}

void worker(void *) {
  // Network constructors run after Arduino initialization, never in a global constructor.
  WiFiClientSecure tls;
  tls.setCACert(AWS_ROOT_CA);
  tls.setCertificate(AWS_CLIENT_CERT);
  tls.setPrivateKey(AWS_CLIENT_KEY);
  tls.setHandshakeTimeout(8);
  tls.setTimeout(4000);
  MQTTClient mqtt(256,4096);
  mqtt.begin(AWS_ENDPOINT,8883,tls);
  mqtt.setOptions(30,true,4000);
  configTime(0,0,"pool.ntp.org","time.google.com");
  uint32_t sequence = 0, lastConnect = 0, lastPublish = 0, lastCamera = 0;
  bool forcePublish = false;
  for (;;) {
    const bool online = WiFi.status() == WL_CONNECTED;
    const bool clock = epochMs() > 1700000000000LL;
    if (!online && mqtt.connected()) mqtt.disconnect();
    const bool connected = online && mqtt.connected();
    portENTER_CRITICAL(&mux);
    state.clockReady = clock;
    state.connected = connected;
    portEXIT_CRITICAL(&mux);
    if (!online || !clock) { vTaskDelay(pdMS_TO_TICKS(250)); continue; }
    if (!mqtt.connected()) {
      if (!lastConnect || millis()-lastConnect >= 15000) {
        lastConnect = millis();
        portENTER_CRITICAL(&mux);
        ++state.connectAttempts;
        portEXIT_CRITICAL(&mux);
        const bool ok = mqtt.connect(AWS_CLIENT_ID);
        portENTER_CRITICAL(&mux);
        state.connected = ok;
        state.mqttError = int(mqtt.lastError());
        state.mqttReturnCode = int(mqtt.returnCode());
        if (ok) ++state.connections;
        else ++state.errors;
        portEXIT_CRITICAL(&mux);
        forcePublish = ok;
      }
      if (!mqtt.connected()) { vTaskDelay(pdMS_TO_TICKS(100)); continue; }
    }
    mqtt.loop();
    if (forcePublish || !lastPublish || millis()-lastPublish >= PUBLISH_MS) {
      lastPublish = millis();
      forcePublish = false;
      const uint32_t id = ++sequence;
      const int64_t timestamp = epochMs();
      String payload = makePayload(id,timestamp);
      if (!payload.length() || payload.length() >= sizeof(acknowledgedPayload)) {
        portENTER_CRITICAL(&mux);
        ++state.buildErrors;
        portEXIT_CRITICAL(&mux);
      } else {
        // QoS 1 returns after broker PUBACK; persistence is verified separately in DynamoDB.
        const bool ok = mqtt.publish(AWS_DATA_TOPIC,payload,false,1);
        const bool stillConnected = mqtt.connected();
        portENTER_CRITICAL(&mux);
        state.connected = stillConnected;
        state.mqttError = int(mqtt.lastError());
        if (ok) {
          ++state.published;
          state.lastSequence = id;
          state.payloadBytes = payload.length();
          state.lastPublishEpochMs = timestamp;
        } else ++state.errors;
        portEXIT_CRITICAL(&mux);
        if (ok && xSemaphoreTake(payloadMutex,pdMS_TO_TICKS(50)) == pdTRUE) {
          strlcpy(acknowledgedPayload,payload.c_str(),sizeof(acknowledgedPayload));
          xSemaphoreGive(payloadMutex);
        }
      }
    }
    if (!lastCamera || millis()-lastCamera >= CAMERA_MS) {
      lastCamera = millis();
      WiFiClient cameraSocket;
      // HTTPClient borrows this socket and calls stop() in its destructor, even
      // after end() when the peer already closed. The socket must outlive it.
      HTTPClient http;
      http.setReuse(false);
      http.setConnectTimeout(2000);
      http.setTimeout(30000);
      int code = -1;
      bool valid = false;
      if (http.begin(cameraSocket,String(CAMERA_BASE_URL)+"/infer")) {
        code = http.POST("");
        if (code == 200) {
          JsonDocument response;
          const auto error = deserializeJson(response,http.getString());
          valid = !error && response["valid"].as<bool>() && response["model_version"].as<unsigned>() == 6 && response["project_id"].as<unsigned>() == 1174166;
        }
        http.end();
      }
      portENTER_CRITICAL(&mux);
      ++state.cameraRequests;
      state.cameraHttp = code;
      if (valid) ++state.cameraOk;
      else ++state.cameraErrors;
      portEXIT_CRITICAL(&mux);
      // CAM sends its result independently over encrypted ESP-NOW, including an error packet.
      forcePublish = true;
    }
    vTaskDelay(pdMS_TO_TICKS(20));
  }
}
}

bool begin(Builder builder) {
  makePayload = builder;
  payloadMutex = xSemaphoreCreateMutex();
  if (!builder || !payloadMutex) return false;
  const bool ok = xTaskCreatePinnedToCore(worker,"aws-mqtt",16384,nullptr,1,&taskHandle,1) == pdPASS;
  portENTER_CRITICAL(&mux);
  state.taskReady = ok;
  portEXIT_CRITICAL(&mux);
  return ok;
}

const char *deviceId() { return AWS_DEVICE_ID; }

String lastPayload() {
  if (!payloadMutex || xSemaphoreTake(payloadMutex,pdMS_TO_TICKS(50)) != pdTRUE)
    return "{\"error\":\"telemetry_busy\"}";
  String copy = acknowledgedPayload[0] ? String(acknowledgedPayload) : "{\"error\":\"no_acknowledged_publication\"}";
  xSemaphoreGive(payloadMutex);
  return copy;
}

String statusJson() {
  portENTER_CRITICAL(&mux);
  State s = state;
  portEXIT_CRITICAL(&mux);
  char json[1000];
  snprintf(json,sizeof(json),
    "{\"ready\":%s,\"clock_ready\":%s,\"mqtt_connected\":%s,\"qos\":1,\"publish_interval_ms\":%lu,"
    "\"connect_attempts\":%lu,\"connections\":%lu,\"published\":%lu,\"errors\":%lu,\"build_errors\":%lu,"
    "\"last_sequence\":%lu,\"last_publish_epoch_ms\":%lld,\"payload_bytes\":%lu,\"mqtt_error\":%d,\"mqtt_return_code\":%d,"
    "\"camera_interval_ms\":%lu,\"camera_requests\":%lu,\"camera_ok\":%lu,\"camera_errors\":%lu,\"camera_http\":%d,"
    "\"worker_stack_free_bytes\":%u}",s.taskReady?"true":"false",s.clockReady?"true":"false",s.connected?"true":"false",
    (unsigned long)PUBLISH_MS,(unsigned long)s.connectAttempts,(unsigned long)s.connections,(unsigned long)s.published,
    (unsigned long)s.errors,(unsigned long)s.buildErrors,(unsigned long)s.lastSequence,(long long)s.lastPublishEpochMs,
    (unsigned long)s.payloadBytes,s.mqttError,s.mqttReturnCode,(unsigned long)CAMERA_MS,(unsigned long)s.cameraRequests,
    (unsigned long)s.cameraOk,(unsigned long)s.cameraErrors,s.cameraHttp,
    taskHandle?unsigned(uxTaskGetStackHighWaterMark(taskHandle)):0);
  return String(json);
}
}
