#include "MotionModel.h"
#include <RutaSaludMotion.h>
#include <esp_heap_caps.h>
#include <esp_timer.h>

static_assert(EI_CLASSIFIER_PROJECT_ID == 1175229, "Proyecto de movimiento incorrecto");
static_assert(EI_CLASSIFIER_RAW_SAMPLES_PER_FRAME == 6 && EI_CLASSIFIER_FREQUENCY == 100,
              "Conservar seis ejes a 100 Hz");
static_assert(EI_CLASSIFIER_DSP_INPUT_FRAME_SIZE == 1200 && EI_CLASSIFIER_LABEL_COUNT == 3,
              "Ventana o clases incorrectas");
static_assert(EI_CLASSIFIER_QUANTIZATION_ENABLED == 1 && EI_CLASSIFIER_HAS_DATA_NORMALIZATION == 1,
              "Usar modelo INT8 con StandardScaler exportado");

namespace MotionModel {
namespace {
constexpr unsigned WINDOW = 200, AXES = 6, STRIDE = 50;
constexpr int64_t MAX_RESULT_AGE_US = 1000000;
QueueHandle_t inputQueue = nullptr;
TaskHandle_t workerHandle = nullptr;
portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
float ring[WINDOW][AXES] = {};
float work[WINDOW * AXES] = {};
int64_t times[WINDOW] = {};

struct State {
  bool ready = false, hasValue = false;
  uint32_t results = 0, errors = 0, queueDrops = 0, windowResets = 0, staleWindows = 0;
  uint32_t firstSeq = 0, lastSeq = 0, inputSeq = 0, totalUs = 0, maxTotalUs = 0;
  int lastError = 0, winner = 0;
  int64_t firstUs = 0, lastUs = 0, finishedUs = 0, dspUs = 0, inferenceUs = 0;
  float probability[3] = {};
} state;

int getSignal(size_t offset, size_t length, float *output) {
  if (offset > WINDOW * AXES || length > WINDOW * AXES - offset) return -1;
  memcpy(output, work + offset, length * sizeof(float));
  return 0;
}

void worker(void *) {
  // Also initializes the training-fitted normalization from model_variables.h.
  run_classifier_init();
  bool labelsOk = !strcmp(ei_classifier_inferencing_categories[0], "agitacion") &&
                  !strcmp(ei_classifier_inferencing_categories[1], "movimiento_suave") &&
                  !strcmp(ei_classifier_inferencing_categories[2], "reposo");
  portENTER_CRITICAL(&mux);
  state.ready = labelsOk;
  state.lastError = labelsOk ? 0 : -1000;
  portEXIT_CRITICAL(&mux);
  if (!labelsOk) { vTaskDelete(nullptr); return; }

  unsigned write = 0, filled = 0, sinceResult = 0;
  uint32_t previousSeq = 0;
  int64_t previousUs = 0;
  for (;;) {
    ImuSample sample;
    if (xQueueReceive(inputQueue, &sample, portMAX_DELAY) != pdTRUE) continue;
    const int64_t interval = sample.timeUs - previousUs;
    if (previousUs && (sample.seq != previousSeq + 1 || interval < 5000 || interval > 15000)) {
      filled = 0;
      sinceResult = 0;
      portENTER_CRITICAL(&mux);
      ++state.windowResets;
      state.hasValue = false;
      portEXIT_CRITICAL(&mux);
    }
    previousSeq = sample.seq;
    previousUs = sample.timeUs;
    for (unsigned axis = 0; axis < 3; ++axis) {
      ring[write][axis] = sample.accel[axis]; // m/s2, exactly as training.
      ring[write][axis + 3] = sample.gyro[axis]; // rad/s, not degrees/s.
    }
    times[write] = sample.timeUs;
    write = (write + 1) % WINDOW;
    portENTER_CRITICAL(&mux);
    state.inputSeq = sample.seq;
    portEXIT_CRITICAL(&mux);
    if (filled < WINDOW) {
      if (++filled < WINDOW) continue;
      sinceResult = STRIDE;
    } else ++sinceResult;
    if (sinceResult < STRIDE) continue;
    sinceResult = 0;
    if (esp_timer_get_time() - sample.timeUs > 250000) {
      portENTER_CRITICAL(&mux);
      ++state.staleWindows;
      portEXIT_CRITICAL(&mux);
      continue;
    }
    // Only the worker owns these buffers; no interrupt-disabled 4.8 KB copy.
    for (unsigned i = 0; i < WINDOW; ++i)
      memcpy(work + i * AXES, ring[(write + i) % WINDOW], AXES * sizeof(float));
    signal_t signal;
    signal.total_length = WINDOW * AXES;
    signal.get_data = getSignal;
    ei_impulse_result_t result = {};
    const int64_t started = esp_timer_get_time();
    EI_IMPULSE_ERROR error = run_classifier(&signal, &result, false);
    const int64_t finished = esp_timer_get_time();
    int winner = 0;
    bool finite = true;
    for (unsigned i = 0; i < 3; ++i) {
      const float p = result.classification[i].value;
      finite &= isfinite(p) && p >= 0.0f && p <= 1.0f;
      if (p > result.classification[winner].value) winner = i;
    }
    portENTER_CRITICAL(&mux);
    state.lastError = error != EI_IMPULSE_OK ? int(error) : (finite ? 0 : -1001);
    if (state.lastError) {
      ++state.errors;
      state.hasValue = false;
    } else {
      ++state.results;
      state.hasValue = true;
      state.firstSeq = sample.seq - WINDOW + 1;
      state.lastSeq = sample.seq;
      state.firstUs = times[write];
      state.lastUs = sample.timeUs;
      state.finishedUs = finished;
      state.totalUs = uint32_t(finished - started);
      state.maxTotalUs = max(state.maxTotalUs, state.totalUs);
      state.dspUs = result.timing.dsp_us;
      state.inferenceUs = result.timing.classification_us;
      state.winner = winner;
      for (unsigned i = 0; i < 3; ++i) state.probability[i] = result.classification[i].value;
    }
    portEXIT_CRITICAL(&mux);
  }
}
}

bool begin() {
  inputQueue = xQueueCreate(64, sizeof(ImuSample));
  if (!inputQueue) return false;
  if (xTaskCreatePinnedToCore(worker, "motion", 16384, nullptr, 1, &workerHandle, 1) != pdPASS) {
    vQueueDelete(inputQueue);
    inputQueue = nullptr;
    return false;
  }
  return true;
}

void feed(const ImuSample &sample) {
  if (inputQueue && xQueueSend(inputQueue, &sample, 0) != pdTRUE) {
    portENTER_CRITICAL(&mux);
    ++state.queueDrops;
    portEXIT_CRITICAL(&mux);
  }
}

String statusJson() {
  portENTER_CRITICAL(&mux);
  State s = state;
  portEXIT_CRITICAL(&mux);
  const int64_t age = s.hasValue ? esp_timer_get_time() - s.lastUs : -1;
  const bool valid = s.ready && s.hasValue && age >= 0 && age < MAX_RESULT_AGE_US;
  const float confidence = s.probability[s.winner];
  const char *label = !valid ? "unavailable" : confidence < EI_CLASSIFIER_THRESHOLD ? "uncertain" :
                      ei_classifier_inferencing_categories[s.winner];
  char json[1500];
  snprintf(json, sizeof(json),
    "{\"ready\":%s,\"valid\":%s,\"project_id\":%d,\"deployment_version\":%d,\"training_round\":2,"
    "\"variant\":\"int8\",\"window_ms\":2000,\"stride_ms\":500,\"threshold\":%.2f,"
    "\"label\":\"%s\",\"confidence\":%.6f,\"probabilities\":{\"agitacion\":%.6f,\"movimiento_suave\":%.6f,\"reposo\":%.6f},"
    "\"results\":%lu,\"first_seq\":%lu,\"last_seq\":%lu,\"input_seq\":%lu,"
    "\"first_time_us\":%lld,\"last_time_us\":%lld,\"finished_time_us\":%lld,\"age_ms\":%lld,"
    "\"dsp_us\":%lld,\"inference_us\":%lld,\"total_us\":%lu,\"max_total_us\":%lu,"
    "\"last_error\":%d,\"errors\":%lu,\"queue_drops\":%lu,\"window_resets\":%lu,\"stale_windows\":%lu,"
    "\"worker_stack_free_bytes\":%u,\"free_heap\":%u,\"minimum_free_heap\":%u,\"heap_integrity\":%s}",
    s.ready ? "true" : "false", valid ? "true" : "false", EI_CLASSIFIER_PROJECT_ID,
    EI_CLASSIFIER_PROJECT_DEPLOY_VERSION, double(EI_CLASSIFIER_THRESHOLD), label, confidence,
    s.probability[0], s.probability[1], s.probability[2], (unsigned long)s.results,
    (unsigned long)s.firstSeq, (unsigned long)s.lastSeq, (unsigned long)s.inputSeq,
    (long long)s.firstUs, (long long)s.lastUs, (long long)s.finishedUs, (long long)(age < 0 ? -1 : age / 1000),
    (long long)s.dspUs, (long long)s.inferenceUs, (unsigned long)s.totalUs, (unsigned long)s.maxTotalUs,
    s.lastError, (unsigned long)s.errors, (unsigned long)s.queueDrops, (unsigned long)s.windowResets,
    (unsigned long)s.staleWindows, workerHandle ? unsigned(uxTaskGetStackHighWaterMark(workerHandle)) : 0,
    unsigned(ESP.getFreeHeap()), unsigned(ESP.getMinFreeHeap()), heap_caps_check_integrity_all(false) ? "true" : "false");
  return String(json);
}
}
