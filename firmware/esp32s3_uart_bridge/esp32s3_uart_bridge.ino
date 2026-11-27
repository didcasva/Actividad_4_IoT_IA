// Puente temporal USB nativo de ESP32-S3 -> UART de la ESP32-CAM.
// Perfil obligatorio: USB-OTG (TinyUSB), USB CDC On Boot Enabled.
// La velocidad UART es FIJA: usar 115200 tambien en esptool y el monitor.
// Cableado propuesto, pendiente de identificar la placa S3 fisica:
// S3 GPIO17 (TX) -> CAM U0R, S3 GPIO18 (RX) <- CAM U0T, GND comun.
// Alimentacion y modo de arranque: consultar ../../docs/programar-camara.md.

#include <Arduino.h>

#if !defined(CONFIG_IDF_TARGET_ESP32S3)
#error "Este programa es exclusivamente para la ESP32-S3 usada como puente."
#elif !defined(ARDUINO_USB_MODE) || ARDUINO_USB_MODE != 0
#error "Seleccionar USB Mode: USB-OTG (TinyUSB)."
#elif !ARDUINO_USB_CDC_ON_BOOT
#error "Seleccionar USB CDC On Boot: Enabled."
#endif

#include "USB.h"
#include "BridgeBuffer.h"

constexpr uint32_t TARGET_BAUD = 115200;
constexpr int TARGET_TX = 17;
constexpr int TARGET_RX = 18;

HardwareSerial targetUart(1);
BridgeBuffer toCamera;
BridgeBuffer toComputer;

void setup() {
  // Las senales DTR/RTS del PC no deben reiniciar el puente.
  // La CAM entra al cargador manualmente con IO0 a GND y su boton RST.
  USBSerial.enableReboot(false);
  USBSerial.setDebugOutput(false);
  USBSerial.setRxBufferSize(4096);
  USBSerial.setTxTimeoutMs(0);
  targetUart.setRxBufferSize(4096);
  targetUart.setTxBufferSize(1024);
  targetUart.begin(TARGET_BAUD, SERIAL_8N1, TARGET_RX, TARGET_TX);
  // Arduino inicia USBSerial y USB automaticamente con CDC On Boot.
  // No imprimir mensajes: este puerto transporta el protocolo binario.
}

void loop() {
  // availableForWrite() aplica la contrapresion del USB sin depender de
  // operator bool(), cuya condicion DTR/RTS varia entre monitores serie.
  // Al cerrar el PC los buffers son finitos; no se conserva un log continuo.
  toCamera.transfer(USBSerial, targetUart);
  toComputer.transfer(targetUart, USBSerial);
  delay(1);
}
