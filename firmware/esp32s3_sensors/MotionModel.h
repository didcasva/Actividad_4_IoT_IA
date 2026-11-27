#pragma once
#include "SensorState.h"

namespace MotionModel {
// Acquisition never waits for inference. All SDK calls belong to one worker.
bool begin();
void feed(const ImuSample &sample);
String statusJson();
}
