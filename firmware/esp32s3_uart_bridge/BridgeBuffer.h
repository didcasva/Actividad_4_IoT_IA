#pragma once

#include <stddef.h>
#include <stdint.h>

// Conserva los bytes no aceptados por el destino entre vueltas del bucle.
// Permite atender ambos sentidos sin esperar indefinidamente al USB.
class BridgeBuffer {
public:
  void clear() {
    used = 0;
    sent = 0;
  }

  template <typename Source, typename Destination>
  void transfer(Source& source, Destination& destination) {
    if (sent == used) {
      clear();
      int available = source.available();
      if (available <= 0) return;
      size_t count = static_cast<size_t>(available);
      if (count > sizeof(bytes)) count = sizeof(bytes);
      used = source.read(bytes, count);
    }

    int space = destination.availableForWrite();
    if (space <= 0) return;
    size_t count = used - sent;
    if (count > static_cast<size_t>(space)) count = space;
    if (count > 0) sent += destination.write(bytes + sent, count);
  }

private:
  uint8_t bytes[512];
  size_t used = 0;
  size_t sent = 0;
};
