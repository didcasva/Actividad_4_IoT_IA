#pragma once
#include <Arduino.h>
namespace AlarmState {
void begin(uint32_t bootId);
// Called only from loop, on model snapshots; never performs network I/O.
void observe(const String &environment, const String &motion, const String &image);
String statusJson();
}
