#pragma once
#include <Arduino.h>

namespace EnvironmentModel {
bool begin();
void observe(bool readOk, float temperature, float humidity, int64_t timeUs, uint32_t readId);
String statusJson();
}
