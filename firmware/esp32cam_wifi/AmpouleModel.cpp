#include "AmpouleModel.h"
#include <RutaSaludAmpouleDemoR3.h>
#include "edge-impulse-sdk/dsp/image/processing.hpp"
#include "jpeg_decoder.h"
#include "esp_heap_caps.h"
#include <limits.h>

static_assert(EI_CLASSIFIER_PROJECT_ID == 1174166 && EI_CLASSIFIER_PROJECT_DEPLOY_VERSION == 2 && EI_CLASSIFIER_QUANTIZATION_ENABLED == 0,
              "Se requiere el export de demostracion R3 float32 comprobado");
static_assert(EI_CLASSIFIER_INPUT_WIDTH == 96 && EI_CLASSIFIER_INPUT_HEIGHT == 96 && EI_CLASSIFIER_LABEL_COUNT == 2,
              "Revisar preprocesamiento y etiquetas");

// SDK global constructors run before Arduino initializes PSRAM. Their small startup
// allocations must use internal RAM; switch only when setup() starts the model.
static bool modelHeapReady = false;
void *ei_malloc(size_t size) { return heap_caps_malloc(size, (modelHeapReady ? MALLOC_CAP_SPIRAM : MALLOC_CAP_INTERNAL) | MALLOC_CAP_8BIT); }
void *ei_calloc(size_t count, size_t size) {
  if (size && count > SIZE_MAX / size) return nullptr;
  return heap_caps_calloc(count, size, (modelHeapReady ? MALLOC_CAP_SPIRAM : MALLOC_CAP_INTERNAL) | MALLOC_CAP_8BIT);
}
void ei_free(void *pointer) { heap_caps_free(pointer); }

namespace AmpouleModel {
static uint8_t *decoded = nullptr, *input = nullptr;
static bool initialized = false;
static int initError = 0;
static uint32_t successful = 0, failures = 0;
static Observation last;
constexpr unsigned DECODE_WIDTH = 200, DECODE_HEIGHT = 150;
constexpr size_t DECODE_BYTES = DECODE_WIDTH * DECODE_HEIGHT * 3;
// crop_and_interpolate first writes the full 150x150 crop into its destination,
// then resizes in place. The destination must fit that intermediate image.
constexpr size_t INPUT_STAGING_BYTES = DECODE_HEIGHT * DECODE_HEIGHT * 3;
constexpr size_t GUARD_BYTES = 16;
static_assert(INPUT_SIZE <= DECODE_HEIGHT, "Revisar capacidad del recorte intermedio");
static bool guardIntact(const uint8_t *data, size_t size) {
  for (unsigned i = 0; i < GUARD_BYTES; ++i) if (data[size+i] != 0xa5) return false;
  return true;
}

static int getData(size_t offset, size_t count, float *output) {
  if (!input || offset > INPUT_SIZE * INPUT_SIZE || count > INPUT_SIZE * INPUT_SIZE - offset) return -1;
  for (size_t i = 0; i < count; ++i) {
    const uint8_t *p = input + (offset + i) * 3;
    output[i] = float((uint32_t(p[0]) << 16) | (uint32_t(p[1]) << 8) | p[2]);
  }
  return 0;
}

bool begin() {
  if (initialized) return true;
  modelHeapReady = true;
  decoded = static_cast<uint8_t *>(ei_malloc(DECODE_BYTES + GUARD_BYTES));
  input = static_cast<uint8_t *>(ei_calloc(INPUT_STAGING_BYTES + GUARD_BYTES, 1));
  if (!decoded || !input) { initError = -100; return false; }
  // Exercise the actual SDK crop with its full staging capacity before enabling inference.
  // This synthetic self-test is never published as an observation.
  memset(decoded, 0, DECODE_BYTES);
  memset(decoded + DECODE_BYTES, 0xa5, GUARD_BYTES);
  memset(input + INPUT_STAGING_BYTES, 0xa5, GUARD_BYTES);
  if (ei::image::processing::crop_and_interpolate_rgb888(decoded, DECODE_WIDTH, DECODE_HEIGHT, input, INPUT_SIZE, INPUT_SIZE) ||
      !guardIntact(decoded, DECODE_BYTES) || !guardIntact(input, INPUT_STAGING_BYTES) ||
      !heap_caps_check_integrity_all(false)) {
    initError = -109; return false;
  }
  run_classifier_init();
  signal_t signal; signal.total_length = INPUT_SIZE * INPUT_SIZE; signal.get_data = getData;
  ei_impulse_result_t test = {};
  // Black-buffer self-test initializes the EON arena. Its output is never an observation or radio message.
  EI_IMPULSE_ERROR status = run_classifier(&signal, &test, false);
  initError = int(status);
  initialized = status == EI_IMPULSE_OK;
  return initialized;
}

bool ready() { return initialized; }
Observation &observation() { return last; }
const char *labelName(uint8_t label) { return label == 1 ? "Ampolla" : label == 2 ? "Ampolla_rota" : "ninguna"; }

bool analyze(const camera_fb_t *frame, uint32_t frameId) {
  const uint32_t sequence = last.sequence + 1;
  last = Observation{};
  last.sequence = sequence; last.frameId = frameId; last.capturedMs = millis();
  auto fail = [](int code) { last.error = code; ++failures; return false; };
  if (!initialized || !frame) return fail(-101);
  if (frame->format != PIXFORMAT_JPEG || frame->width != 1600 || frame->height != 1200) return fail(-102);
  last.imageWidth = frame->width; last.imageHeight = frame->height;
  last.roiSize = frame->height; last.roiX = (frame->width - frame->height) / 2;
  uint32_t started = micros();
  memset(decoded + DECODE_BYTES, 0xa5, GUARD_BYTES);
  memset(input + INPUT_STAGING_BYTES, 0xa5, GUARD_BYTES);
  esp_jpeg_image_cfg_t config = {};
  config.indata = frame->buf; config.indata_size = frame->len;
  config.outbuf = decoded; config.outbuf_size = DECODE_BYTES;
  config.out_format = JPEG_IMAGE_FORMAT_RGB888; config.out_scale = JPEG_IMAGE_SCALE_1_8;
  esp_jpeg_image_output_t info = {};
  esp_err_t error = esp_jpeg_decode(&config, &info);
  if (error != ESP_OK || info.width != DECODE_WIDTH || info.height != DECODE_HEIGHT || info.output_len > DECODE_BYTES) return fail(-103);
  if (!guardIntact(decoded, DECODE_BYTES)) return fail(-105);
  if (ei::image::processing::crop_and_interpolate_rgb888(decoded, DECODE_WIDTH, DECODE_HEIGHT, input, INPUT_SIZE, INPUT_SIZE)) return fail(-104);
  if (!guardIntact(input, INPUT_STAGING_BYTES)) return fail(-106);
  last.preprocessBuffersIntact = true;
  last.preprocessUs = micros() - started;
  signal_t signal; signal.total_length = INPUT_SIZE * INPUT_SIZE; signal.get_data = getData;
  ei_impulse_result_t result = {};
  started = micros();
  EI_IMPULSE_ERROR status = run_classifier(&signal, &result, false);
  last.inferenceUs = micros() - started;
  if (status != EI_IMPULSE_OK) return fail(int(status));
  last.heapIntact = heap_caps_check_integrity_all(false);
  if (!last.heapIntact) return fail(-107);
  for (size_t i = 0; i < result.bounding_boxes_count; ++i) {
    const auto &box = result.bounding_boxes[i];
    if (box.value < EI_CLASSIFIER_OBJECT_DETECTION_THRESHOLD || !box.width || !box.height) continue;
    uint8_t label = !strcmp(box.label, "Ampolla") ? 1 : !strcmp(box.label, "Ampolla_rota") ? 2 : 0;
    if (!label) continue;
    ++last.totalCount;
    if (last.count < MAX_BOXES) {
      last.boxes[last.count++] = {label, box.value, uint16_t(box.x), uint16_t(box.y), uint16_t(box.width), uint16_t(box.height)};
    }
  }
  last.valid = true;
  ++successful;
  return true;
}

String statusJson() {
  return String("{\"model_version\":6,\"project_id\":1174166,\"impulse_id\":5,\"deployment_version\":2,\"quantized\":false,\"input_width\":96,\"input_height\":96,") +
    "\"channels\":\"Grayscale\",\"threshold\":0.2,\"kernels\":\"reference\",\"self_test_passed\":" +
    (initialized ? "true" : "false") + ",\"initialization_error\":" + initError +
    ",\"successful_inferences\":" + successful + ",\"failed_inferences\":" + failures +
    ",\"last_sequence\":" + last.sequence + "}";
}

String resultJson(const char *bootId) {
  String json = "{\"camera_boot_id\":\"" + String(bootId) + "\",\"model_version\":6,\"project_id\":1174166,\"impulse_id\":5,\"deployment_version\":2,\"quantized\":false,\"model_ready\":" + (initialized ? "true" : "false");
  json += ",\"valid\":" + String(last.valid ? "true" : "false") + ",\"error\":" + last.error;
  json += ",\"sequence\":" + String(last.sequence) + ",\"frame_id\":" + last.frameId + ",\"captured_ms\":" + last.capturedMs;
  json += ",\"preprocess_us\":" + String(last.preprocessUs) + ",\"inference_us\":" + last.inferenceUs;
  json += ",\"preprocess_buffers_intact\":" + String(last.preprocessBuffersIntact ? "true" : "false");
  json += ",\"heap_intact\":" + String(last.heapIntact ? "true" : "false");
  json += ",\"espnow_sequence\":" + String(last.radioSequence) + ",\"input_width\":96,\"input_height\":96,\"threshold\":0.2";
  json += ",\"roi\":{\"x\":" + String(last.roiX) + ",\"y\":" + last.roiY + ",\"size\":" + last.roiSize + "}";
  json += ",\"count\":" + String(last.count) + ",\"total_count\":" + last.totalCount + ",\"detections\":[";
  for (unsigned i = 0; i < last.count; ++i) {
    const Box &b = last.boxes[i];
    if (i) json += ',';
    json += "{\"label\":\"" + String(labelName(b.label)) + "\",\"confidence\":" + String(b.confidence, 4);
    json += ",\"x\":" + String(b.x) + ",\"y\":" + b.y + ",\"width\":" + b.width + ",\"height\":" + b.height + "}";
  }
  return json + "]}";
}

uint8_t *makeInputBmp(size_t &length) {
  if (!last.valid) return nullptr;
  length = 54 + INPUT_SIZE * INPUT_SIZE * 3;
  auto *bmp = static_cast<uint8_t *>(ei_calloc(length, 1));
  if (!bmp) return nullptr;
  auto put32 = [bmp](unsigned offset, uint32_t value) { for (unsigned i = 0; i < 4; ++i) bmp[offset+i] = value >> (8*i); };
  bmp[0] = 'B'; bmp[1] = 'M'; put32(2, length); put32(10, 54); put32(14, 40);
  put32(18, INPUT_SIZE); put32(22, INPUT_SIZE); bmp[26] = 1; bmp[28] = 24;
  put32(34, INPUT_SIZE * INPUT_SIZE * 3);
  for (unsigned y = 0; y < INPUT_SIZE; ++y) for (unsigned x = 0; x < INPUT_SIZE; ++x) {
    const uint8_t *pixel = input + (y * INPUT_SIZE + x) * 3;
    // Same fixed-point grayscale coefficients used by the SDK quantized image DSP.
    uint8_t gray = (uint32_t(pixel[0])*19595 + uint32_t(pixel[1])*38469 + uint32_t(pixel[2])*7471) >> 16;
    unsigned offset = 54 + ((INPUT_SIZE - 1 - y) * INPUT_SIZE + x) * 3;
    bmp[offset] = bmp[offset+1] = bmp[offset+2] = gray;
  }
  return bmp;
}
}
