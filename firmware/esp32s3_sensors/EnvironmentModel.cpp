#include "EnvironmentModel.h"
#include "EnvironmentParams.h"
#include <esp_timer.h>

namespace EnvironmentModel {
namespace {
portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
struct State {
  bool ready = false, lastReadOk = false;
  uint32_t sourceReadId = 0, results = 0, invalidReads = 0, errors = 0, inferenceUs = 0, maxInferenceUs = 0;
  int64_t timeUs = 0;
  float temperature = 0, humidity = 0, distanceSquared = 0, score = 0;
} state;

float distanceSquared(float temperature, float humidity) {
  const float t = temperature - EnvironmentParams::CENTER_T;
  const float h = humidity - EnvironmentParams::CENTER_H;
  return max(0.0f, t*t*EnvironmentParams::INV_TT + 2.0f*t*h*EnvironmentParams::INV_TH + h*h*EnvironmentParams::INV_HH);
}
}

bool begin() {
  // No training or automatic baseline updates on the device: the evaluated model is fixed.
  const bool ok = EnvironmentParams::TRAINING_SAMPLES >= 60 &&
                  isfinite(EnvironmentParams::CENTER_T) && isfinite(EnvironmentParams::CENTER_H) &&
                  isfinite(EnvironmentParams::THRESHOLD_SQUARED) && EnvironmentParams::THRESHOLD_SQUARED > 0 &&
                  EnvironmentParams::INV_TT > 0 && EnvironmentParams::INV_HH > 0 &&
                  EnvironmentParams::INV_TT*EnvironmentParams::INV_HH > EnvironmentParams::INV_TH*EnvironmentParams::INV_TH &&
                  distanceSquared(EnvironmentParams::CENTER_T, EnvironmentParams::CENTER_H) == 0.0f;
  portENTER_CRITICAL(&mux);
  state.ready = ok;
  if (!ok) ++state.errors;
  portEXIT_CRITICAL(&mux);
  return ok;
}

void observe(bool readOk, float temperature, float humidity, int64_t timeUs, uint32_t readId) {
  const bool inputOk = readOk && isfinite(temperature) && isfinite(humidity) &&
                       temperature >= 0 && temperature <= 50 && humidity >= 0 && humidity <= 100;
  if (!inputOk) {
    portENTER_CRITICAL(&mux);
    state.lastReadOk = false;
    ++state.invalidReads;
    portEXIT_CRITICAL(&mux);
    return;
  }
  const int64_t start = esp_timer_get_time();
  const float distance = distanceSquared(temperature, humidity);
  const float score = distance / EnvironmentParams::THRESHOLD_SQUARED;
  const uint32_t duration = uint32_t(esp_timer_get_time() - start);
  const bool finite = isfinite(distance) && isfinite(score);
  portENTER_CRITICAL(&mux);
  state.lastReadOk = finite;
  if (!finite) ++state.errors;
  else if (state.ready) {
    ++state.results;
    state.sourceReadId = readId;
    state.timeUs = timeUs;
    state.temperature = temperature;
    state.humidity = humidity;
    state.distanceSquared = distance;
    state.score = score;
    state.inferenceUs = duration;
    state.maxInferenceUs = max(state.maxInferenceUs, duration);
  }
  portEXIT_CRITICAL(&mux);
}

String statusJson() {
  portENTER_CRITICAL(&mux);
  State s = state;
  portEXIT_CRITICAL(&mux);
  const int64_t ageMs = s.results ? (esp_timer_get_time() - s.timeUs)/1000 : -1;
  const bool valid = s.ready && s.lastReadOk && s.results && ageMs >= 0 && ageMs < 3000;
  const char *label = !valid ? "unavailable" : s.score > 1.0f ? "atipico" : "habitual";
  char json[1000];
  snprintf(json, sizeof(json),
    "{\"ready\":%s,\"valid\":%s,\"model_type\":\"gaussian_novelty\",\"model_version\":%u,"
    "\"model_sha256\":\"%s\",\"training_samples\":%u,\"label\":\"%s\",\"anomaly_score\":%.7f,"
    "\"mahalanobis_squared\":%.7f,\"threshold_squared\":%.7f,\"score_is_probability\":false,"
    "\"temperature_c\":%.2f,\"humidity_pct\":%.2f,\"source_read_id\":%lu,\"time_us\":%lld,\"age_ms\":%lld,"
    "\"results\":%lu,\"invalid_reads\":%lu,\"errors\":%lu,\"inference_us\":%lu,\"max_inference_us\":%lu}",
    s.ready ? "true" : "false", valid ? "true" : "false", EnvironmentParams::VERSION,
    EnvironmentParams::MODEL_SHA256, EnvironmentParams::TRAINING_SAMPLES, label, s.score,
    s.distanceSquared, double(EnvironmentParams::THRESHOLD_SQUARED), s.temperature, s.humidity,
    (unsigned long)s.sourceReadId, (long long)s.timeUs, (long long)ageMs, (unsigned long)s.results,
    (unsigned long)s.invalidReads, (unsigned long)s.errors, (unsigned long)s.inferenceUs, (unsigned long)s.maxInferenceUs);
  return String(json);
}
}
