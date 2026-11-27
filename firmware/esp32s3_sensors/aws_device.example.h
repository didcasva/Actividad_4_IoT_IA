#pragma once
#include <pgmspace.h>
// Generate aws_device.h with scripts/setup_aws_telemetry.py. Never commit private keys.
static constexpr char AWS_ENDPOINT[] = "ACCOUNT-ENDPOINT-ats.iot.us-east-1.amazonaws.com";
static constexpr char AWS_CLIENT_ID[] = "AUTHORIZED_THING_CLIENT_ID";
static constexpr char AWS_DEVICE_ID[] = "esp32_01";
static constexpr char AWS_DATA_TOPIC[] = "AUTHORIZED_TELEMETRY_TOPIC";
static constexpr char CAMERA_BASE_URL[] = "http://CAMERA_PRIVATE_IP";
static const char AWS_ROOT_CA[] PROGMEM = "ROOT_CA_PEM";
static const char AWS_CLIENT_CERT[] PROGMEM = "EXISTING_DEVICE_CERTIFICATE_PEM";
static const char AWS_CLIENT_KEY[] PROGMEM = "EXISTING_PRIVATE_KEY_PEM";
