#pragma once
#include <Arduino.h>
namespace McpServer {
using Reader = String (*)(const char *tool);
bool begin(Reader reader, const char *firmware);
String statusJson();
}
