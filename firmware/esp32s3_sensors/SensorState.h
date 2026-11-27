#pragma once
#include <Arduino.h>

struct ImuSample {
  uint32_t seq = 0;
  int64_t timeUs = 0;
  float accel[3] = {};
  float gyro[3] = {};
  float dieTemperature = 0;
};

struct SensorState {
  ImuSample imu;
  bool imuReady = false;
  bool imuLastOk = false;
  uint8_t address = 0;
  uint8_t whoAmI = 0;
  uint32_t imuErrors = 0;
  uint32_t initErrors = 0;
  uint32_t intervalMinUs = UINT32_MAX;
  uint32_t intervalMaxUs = 0;
  uint32_t longIntervals = 0;
  uint32_t clippedSamples = 0;
  uint32_t queueDrops = 0;
  uint32_t usbDrops = 0;
  bool streaming = false;
  bool dhtLastOk = false;
  uint32_t dhtAttempts = 0;
  uint32_t dhtOk = 0;
  uint32_t dhtErrors = 0;
  int64_t dhtTimeUs = 0;
  int64_t dhtAttemptUs = 0;
  float temperature = 0;
  float humidity = 0;
};
