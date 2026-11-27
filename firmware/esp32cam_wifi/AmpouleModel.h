#pragma once
#include <Arduino.h>
#include "esp_camera.h"

namespace AmpouleModel {
constexpr unsigned INPUT_SIZE = 96;
constexpr unsigned MAX_BOXES = 32;
struct Box { uint8_t label; float confidence; uint16_t x, y, width, height; };
struct Observation {
  bool valid = false, preprocessBuffersIntact = false, heapIntact = false;
  int error = 0;
  uint32_t sequence = 0, frameId = 0, capturedMs = 0;
  uint32_t preprocessUs = 0, inferenceUs = 0, radioSequence = 0;
  uint16_t imageWidth = 0, imageHeight = 0, roiX = 0, roiY = 0, roiSize = 0;
  unsigned count = 0, totalCount = 0;
  Box boxes[MAX_BOXES] = {};
};
bool begin();
bool ready();
bool analyze(const camera_fb_t *frame, uint32_t frameId);
Observation &observation();
const char *labelName(uint8_t label);
String statusJson();
String resultJson(const char *bootId);
uint8_t *makeInputBmp(size_t &length);
}
