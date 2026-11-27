#pragma once
#include <Arduino.h>
#include <ESP32_NOW.h>
#include <atomic>
#include <esp_random.h>
#include <esp_timer.h>
#include <esp_wifi.h>

namespace RutaSalud {
constexpr uint8_t CAMERA_MAC[6] = {0x58,0x2a,0xbd,0x79,0x70,0xc8};
constexpr uint8_t SENSOR_MAC[6] = {0x7c,0x0c,0x5f,0x5b,0x14,0xfc};
enum class Message : uint8_t { Ping=1, Pong=2, Capture=3, CaptureResult=4, Detection=5, Ack=6 };
enum class Ampoule : uint8_t { None=0, Ampolla=1, AmpollaRota=2 };

// Dos ESP32 little-endian. Versionar antes de modificar campos; nunca enviar JPEG aqui.
struct __attribute__((packed)) Packet {
  uint32_t magic = 0x52534C31;
  uint8_t version = 1;
  Message type = Message::Ping;
  uint16_t reserved = 0;
  uint32_t boot = 0, seq = 0, replyBoot = 0, replySeq = 0;
  uint32_t uptimeMs = 0, frameId = 0, jpegBytes = 0, inferenceUs = 0;
  uint16_t width = 0, height = 0, confidencePermille = 0;
  Ampoule label = Ampoule::None;
  uint8_t status = 0;
};
static_assert(sizeof(Packet) == 48 && sizeof(Packet) <= 250, "Revisar protocolo ESP-NOW");

struct LinkStats {
  bool ready = false;
  uint32_t tx = 0, macOk = 0, macFail = 0, apiErrors = 0;
  uint32_t rx = 0, invalid = 0, duplicates = 0, rxDrops = 0, txDrops = 0;
  uint32_t retries = 0, timeouts = 0, acked = 0, pongOk = 0;
  uint32_t lastPingSeq = 0, lastPingRttUs = 0, lastPingRetries = 0;
  uint32_t lastAckSeq = 0, lastAckType = 0, lastAckRttUs = 0;
  uint32_t peerBoot = 0;
  int64_t lastRxUs = 0;
  int64_t detectionRxUs = 0; // Local reception time, never transmitted in Packet.
  Packet capture, detection;
};

class ReliableLink : private ESP_NOW_Peer {
 public:
  explicit ReliableLink(bool camera)
    : ESP_NOW_Peer(camera ? SENSOR_MAC : CAMERA_MAC, 0, WIFI_IF_STA, nullptr), camera_(camera) {}

  bool begin(const uint8_t *pmk, const uint8_t *lmk) {
    boot_ = esp_random();
    rx_ = xQueueCreate(32, sizeof(Packet));
    tx_ = xQueueCreate(8, sizeof(Packet));
    control_ = xQueueCreate(16, sizeof(Packet));
    application_ = xQueueCreate(8, sizeof(Packet));
    if (!rx_ || !tx_ || !control_ || !application_) return false;
    if (!ESP_NOW.begin(pmk) || !setKey(lmk) || !add()) return false;
    if (xTaskCreatePinnedToCore(taskEntry, "ruta-espnow", 6144, this, 1, nullptr, 0) != pdPASS) {
      remove();
      return false;
    }
    portENTER_CRITICAL(&mux_);
    stats_.ready = true;
    portEXIT_CRITICAL(&mux_);
    return true;
  }

  uint32_t enqueue(Packet packet) {
    if (!snapshot().ready || packet.type == Message::Ack || packet.type == Message::Pong) return 0;
    stamp(packet);
    if (!valid(packet) || xQueueSend(tx_, &packet, 0) != pdTRUE) { increment(&LinkStats::txDrops); return 0; }
    return packet.seq;
  }

  bool receive(Packet &packet) { return application_ && xQueueReceive(application_, &packet, 0) == pdTRUE; }

  LinkStats snapshot() {
    portENTER_CRITICAL(&mux_);
    LinkStats result = stats_;
    portEXIT_CRITICAL(&mux_);
    return result;
  }

  uint32_t bootId() const { return boot_; }

  String statusJson() {
    LinkStats s = snapshot();
    uint8_t channel = 0;
    wifi_second_chan_t secondary;
    esp_wifi_get_channel(&channel, &secondary);
    uint8_t own[6] = {};
    esp_wifi_get_mac(WIFI_IF_STA, own);
    const uint8_t *peer = camera_ ? SENSOR_MAC : CAMERA_MAC;
    char json[2048];
    snprintf(json, sizeof(json),
      "{\"ready\":%s,\"encrypted\":%s,\"protocol\":1,\"packet_bytes\":48,\"channel\":%u,"
      "\"mac\":\"%02x:%02x:%02x:%02x:%02x:%02x\",\"peer\":\"%02x:%02x:%02x:%02x:%02x:%02x\","
      "\"boot_id\":%lu,\"peer_boot_id\":%lu,\"peer_age_ms\":%lld,"
      "\"tx\":%lu,\"mac_ok\":%lu,\"mac_fail\":%lu,\"api_errors\":%lu,\"rx\":%lu,"
      "\"invalid\":%lu,\"duplicates\":%lu,\"rx_drops\":%lu,\"tx_drops\":%lu,"
      "\"retries\":%lu,\"timeouts\":%lu,\"acked\":%lu,\"pongs\":%lu,"
      "\"last_ping_seq\":%lu,\"last_ping_rtt_us\":%lu,\"last_ping_retries\":%lu,"
      "\"last_ack_seq\":%lu,\"last_ack_type\":%lu,\"last_ack_rtt_us\":%lu,"
      "\"capture\":{\"seq\":%lu,\"reply_boot\":%lu,\"reply_seq\":%lu,\"status\":%u,"
      "\"frame_id\":%lu,\"jpeg_bytes\":%lu,\"width\":%u,\"height\":%u},"
      "\"detection\":{\"seq\":%lu,\"frame_id\":%lu,\"label\":%u,\"confidence_permille\":%u,\"inference_us\":%lu,\"status\":%u,\"width\":%u,\"height\":%u}}",
      s.ready?"true":"false", s.ready && isEncrypted()?"true":"false", channel,
      own[0],own[1],own[2],own[3],own[4],own[5],peer[0],peer[1],peer[2],peer[3],peer[4],peer[5],
      (unsigned long)boot_, (unsigned long)s.peerBoot,
      s.lastRxUs ? (long long)((esp_timer_get_time()-s.lastRxUs)/1000) : -1LL,
      (unsigned long)s.tx,(unsigned long)s.macOk,(unsigned long)s.macFail,(unsigned long)s.apiErrors,
      (unsigned long)s.rx,(unsigned long)s.invalid,(unsigned long)s.duplicates,
      (unsigned long)s.rxDrops,(unsigned long)s.txDrops,(unsigned long)s.retries,
      (unsigned long)s.timeouts,(unsigned long)s.acked,(unsigned long)s.pongOk,
      (unsigned long)s.lastPingSeq,(unsigned long)s.lastPingRttUs,(unsigned long)s.lastPingRetries,
      (unsigned long)s.lastAckSeq,(unsigned long)s.lastAckType,(unsigned long)s.lastAckRttUs,
      (unsigned long)s.capture.seq,(unsigned long)s.capture.replyBoot,(unsigned long)s.capture.replySeq,s.capture.status,
      (unsigned long)s.capture.frameId,(unsigned long)s.capture.jpegBytes,s.capture.width,s.capture.height,
      (unsigned long)s.detection.seq,(unsigned long)s.detection.frameId,unsigned(s.detection.label),
      s.detection.confidencePermille,(unsigned long)s.detection.inferenceUs,
      s.detection.status, s.detection.width, s.detection.height);
    return String(json);
  }

 private:
  bool camera_;
  uint32_t boot_ = 0, nextSeq_ = 0;
  QueueHandle_t rx_ = nullptr, tx_ = nullptr, control_ = nullptr, application_ = nullptr;
  portMUX_TYPE mux_ = portMUX_INITIALIZER_UNLOCKED;
  LinkStats stats_;
  std::atomic<bool> inFlight_{false};
  Packet pending_;
  bool pendingActive_ = false;
  uint8_t attempts_ = 0;
  int64_t firstSendUs_ = 0, lastSendUs_ = 0;
  struct Seen { uint32_t boot = 0, seq = 0; } seen_[16];
  unsigned seenIndex_ = 0;

  void increment(uint32_t LinkStats::*field) {
    portENTER_CRITICAL(&mux_);
    ++(stats_.*field);
    portEXIT_CRITICAL(&mux_);
  }

  void stamp(Packet &packet) {
    packet.magic = 0x52534C31;
    packet.version = 1;
    packet.reserved = 0;
    packet.boot = boot_;
    portENTER_CRITICAL(&mux_);
    packet.seq = ++nextSeq_;
    portEXIT_CRITICAL(&mux_);
    packet.uptimeMs = millis();
  }

  static bool valid(const Packet &p) {
    if (p.magic != 0x52534C31 || p.version != 1 || p.reserved || !p.seq ||
        unsigned(p.type) < 1 || unsigned(p.type) > 6) return false;
    if ((p.type == Message::Pong || p.type == Message::Ack || p.type == Message::CaptureResult) && !p.replySeq) return false;
    if (p.type == Message::Detection) {
      // 0=real detection; 1=completed inference with no objects; 2=inference/capture error.
      if (p.status > 2 || p.confidencePermille > 1000) return false;
      if (p.status == 0 && (unsigned(p.label) < 1 || unsigned(p.label) > 2)) return false;
      if (p.status != 0 && (p.label != Ampoule::None || p.confidencePermille)) return false;
    }
    return true;
  }

  void onReceive(const uint8_t *data, size_t length, bool broadcast) override {
    Packet packet;
    if (broadcast || length != sizeof(packet)) { increment(&LinkStats::invalid); return; }
    memcpy(&packet, data, sizeof(packet));
    if (!valid(packet)) { increment(&LinkStats::invalid); return; }
    if (xQueueSend(rx_, &packet, 0) != pdTRUE) increment(&LinkStats::rxDrops);
  }

  void onSent(bool success) override {
    increment(success ? &LinkStats::macOk : &LinkStats::macFail);
    inFlight_.store(false);
  }

  void controlReply(const Packet &request, Message type) {
    Packet response;
    response.type = type;
    response.replyBoot = request.boot;
    response.replySeq = request.seq;
    stamp(response);
    if (xQueueSend(control_, &response, 0) != pdTRUE) increment(&LinkStats::txDrops);
  }

  void process(const Packet &packet) {
    const int64_t now = esp_timer_get_time();
    portENTER_CRITICAL(&mux_);
    ++stats_.rx;
    stats_.lastRxUs = now;
    stats_.peerBoot = packet.boot;
    portEXIT_CRITICAL(&mux_);
    if (packet.type == Message::Ack || packet.type == Message::Pong) {
      if (!pendingActive_ || packet.replyBoot != boot_ || packet.replySeq != pending_.seq) return;
      if ((pending_.type == Message::Ping) != (packet.type == Message::Pong)) return;
      portENTER_CRITICAL(&mux_);
      if (packet.type == Message::Pong) {
        ++stats_.pongOk;
        stats_.lastPingSeq = pending_.seq;
        stats_.lastPingRttUs = uint32_t(now-firstSendUs_);
        stats_.lastPingRetries = attempts_-1;
      } else {
        ++stats_.acked;
        stats_.lastAckSeq = pending_.seq;
        stats_.lastAckType = unsigned(pending_.type);
        stats_.lastAckRttUs = uint32_t(now-firstSendUs_);
      }
      portEXIT_CRITICAL(&mux_);
      pendingActive_ = false;
      return;
    }
    // PING duplicado vuelve a producir PONG si se perdio la respuesta anterior.
    if (packet.type == Message::Ping) { controlReply(packet, Message::Pong); return; }
    for (const Seen &item : seen_) {
      if (item.boot == packet.boot && item.seq == packet.seq) {
        increment(&LinkStats::duplicates);
        controlReply(packet, Message::Ack);
        return;
      }
    }
    // Confirmar solo despues de aceptar el comando en una cola acotada.
    if (packet.type == Message::Capture) {
      if (!camera_ || xQueueSend(application_, &packet, 0) != pdTRUE) {
        increment(&LinkStats::rxDrops);
        return;
      }
    } else if (packet.type == Message::CaptureResult || packet.type == Message::Detection) {
      if (camera_ || (packet.type == Message::CaptureResult && packet.replyBoot != boot_)) {
        increment(&LinkStats::invalid);
        return;
      }
      portENTER_CRITICAL(&mux_);
      if (packet.type == Message::CaptureResult) stats_.capture = packet;
      else { stats_.detection = packet; stats_.detectionRxUs = now; }
      portEXIT_CRITICAL(&mux_);
    }
    seen_[seenIndex_] = {packet.boot, packet.seq};
    seenIndex_ = (seenIndex_ + 1) % 16;
    controlReply(packet, Message::Ack);
  }

  bool transmit(const Packet &packet) {
    inFlight_.store(true);
    if (send(reinterpret_cast<const uint8_t *>(&packet), sizeof(packet)) != sizeof(packet)) {
      inFlight_.store(false);
      increment(&LinkStats::apiErrors);
      return false;
    }
    increment(&LinkStats::tx);
    return true;
  }

  static void taskEntry(void *argument) { static_cast<ReliableLink *>(argument)->run(); }

  void run() {
    for (;;) {
      Packet packet;
      for (unsigned count = 0; count < 16 && xQueueReceive(rx_, &packet, 0) == pdTRUE; ++count) process(packet);
      if (!inFlight_.load()) {
        if (xQueueReceive(control_, &packet, 0) == pdTRUE) transmit(packet);
        else {
          if (!pendingActive_ && xQueueReceive(tx_, &pending_, 0) == pdTRUE) {
            pendingActive_ = true;
            attempts_ = 0;
          }
          const int64_t now = esp_timer_get_time();
          if (pendingActive_ && (!attempts_ || now-lastSendUs_ >= 300000)) {
            if (attempts_ >= 3) {
              increment(&LinkStats::timeouts);
              pendingActive_ = false;
            } else {
              if (!attempts_) firstSendUs_ = now;
              else increment(&LinkStats::retries);
              ++attempts_;
              lastSendUs_ = now;
              transmit(pending_);
            }
          }
        }
      }
      vTaskDelay(pdMS_TO_TICKS(1));
    }
  }
};
} // namespace RutaSalud
