#include "AlarmState.h"
#include <ArduinoJson.h>
#include <esp_timer.h>
namespace AlarmState {
namespace {
portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
uint32_t boot = 0;
struct Alarm {
  bool active = false, valid = false;
  uint8_t hits = 0, clears = 0;
  uint32_t sourceBoot = 0, sourceId = 0, episode = 0, transitions = 0;
  uint32_t triggerId = 0;
  float triggerValue = 0;
  int64_t changedUs = 0, observedUs = 0;
};
Alarm states[3];
constexpr const char *NAMES[] = {"ambiente_atipico","agitacion","ampolla_rota"};
constexpr uint8_t REQUIRED[] = {3,4,2};
void update(unsigned index, bool valid, bool positive, bool negative, uint32_t sourceBoot, uint32_t sourceId, float value, int64_t now) {
  Alarm &alarm = states[index];
  alarm.valid = valid;
  if (!valid) { alarm.hits = alarm.clears = 0; return; }
  if (sourceBoot == alarm.sourceBoot && sourceId == alarm.sourceId) return;
  alarm.sourceBoot = sourceBoot;
  alarm.sourceId = sourceId;
  alarm.observedUs = now;
  alarm.hits = positive ? min(unsigned(alarm.hits)+1,unsigned(REQUIRED[index])) : 0;
  alarm.clears = negative ? min(unsigned(alarm.clears)+1,unsigned(REQUIRED[index])) : 0;
  bool active = alarm.active;
  if (!active && alarm.hits >= REQUIRED[index]) {
    active = true; ++alarm.episode; alarm.triggerId = sourceId; alarm.triggerValue = value;
  }
  if (active && alarm.clears >= REQUIRED[index]) active = false;
  if (alarm.active != active) { alarm.active = active; alarm.changedUs = now; ++alarm.transitions; }
}
}
void begin(uint32_t bootId) { boot = bootId; }
void observe(const String &environment, const String &motion, const String &image) {
  JsonDocument env, move, camera;
  const bool parsed = !deserializeJson(env,environment) && !deserializeJson(move,motion) && !deserializeJson(camera,image);
  if (!parsed) return;
  const int64_t now = esp_timer_get_time();
  // Only scalar snapshots are read inside the short critical section.
  const bool ev = env["valid"] | false, mv = move["valid"] | false, iv = camera["valid"] | false;
  const bool ep = env["label"] == "atipico", en = env["label"] == "habitual";
  const bool mp = move["label"] == "agitacion" && (move["confidence"] | 0.0f) >= 0.6f;
  const bool mn = (move["label"] == "reposo" || move["label"] == "movimiento_suave") && (move["confidence"] | 0.0f) >= 0.6f;
  const bool ip = camera["label"] == "Ampolla_rota" && (camera["confidence"] | 0.0f) >= 0.6f;
  const bool in = camera["label"] == "Ampolla" && (camera["confidence"] | 0.0f) >= 0.6f;
  const uint32_t eid = env["source_read_id"] | 0U, mid = move["last_seq"] | 0U;
  const uint32_t cb = camera["radio_boot_id"] | 0U, cid = camera["frame_id"] | 0U;
  const float es = env["anomaly_score"] | 0.0f, ms = move["confidence"] | 0.0f, cs = camera["confidence"] | 0.0f;
  portENTER_CRITICAL(&mux);
  update(0,ev,ep,en,boot,eid,es,now);
  update(1,mv,mp,mn,boot,mid,ms,now);
  update(2,iv,ip,in,cb,cid,cs,now);
  portEXIT_CRITICAL(&mux);
}
String statusJson() {
  Alarm copy[3];
  portENTER_CRITICAL(&mux); memcpy(copy,states,sizeof(copy)); portEXIT_CRITICAL(&mux);
  const int64_t now = esp_timer_get_time();
  JsonDocument doc;
  doc["policy_version"] = 1;
  doc["notification_channel"] = "discord";
  doc["delivery_location"] = "aws";
  doc["cooldown_s"] = 300;
  JsonArray alarms = doc["items"].to<JsonArray>();
  for (unsigned i=0;i<3;++i) {
    const Alarm &a = copy[i];
    JsonObject item = alarms.add<JsonObject>();
    char episode[48];
    snprintf(episode,sizeof(episode),"%08lx-%u-%lu",(unsigned long)boot,i,(unsigned long)a.episode);
    item["name"] = NAMES[i];
    item["active"] = a.active;
    item["data_valid"] = a.valid && a.observedUs && now-a.observedUs < (i==2 ? 120000000LL : 3000000LL);
    item["episode_id"] = episode;
    item["transitions"] = a.transitions;
    item["confirmed_samples"] = a.hits;
    item["required_samples"] = REQUIRED[i];
    item["changed_uptime_ms"] = a.changedUs/1000;
    item["source_id"] = a.sourceId;
    item["trigger_source_id"] = a.triggerId;
    item["trigger_value"] = a.triggerValue;
  }
  String result;
  serializeJson(doc,result);
  return result;
}
}
