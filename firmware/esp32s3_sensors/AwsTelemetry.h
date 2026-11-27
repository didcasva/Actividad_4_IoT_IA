#pragma once
#include <Arduino.h>
namespace AwsTelemetry {
using Builder = String (*)(uint32_t sequence, int64_t epochMs);
bool begin(Builder builder);
const char *deviceId();
String statusJson();
String lastPayload();
}
