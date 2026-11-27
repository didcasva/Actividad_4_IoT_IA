"""Esptool con apertura TinyUSB y envio acompasado para el puente S3.

Ejemplo: python scripts/camera_tool.py --port COM5 flash-id
El destino es siempre ESP32 (CAM); nunca usar este wrapper para cargar la S3.
"""

import argparse
import os
from pathlib import Path
import time


ROOT = Path(__file__).resolve().parents[1]
BYTES_PER_SECOND = 10000  # Menor que los 11520 bytes/s de UART 115200 8N1.
CHUNK_SIZE = 128


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if not args.command:
        parser.error("Indicar una orden de esptool, por ejemplo flash-id.")

    # Debe establecerse antes de importar esptool, que lee la configuracion
    # al importar su modulo loader. La secuencia solo abre el canal USB.
    previous_config = os.environ.get("ESPTOOL_CFGFILE")
    os.environ["ESPTOOL_CFGFILE"] = str(ROOT / "config" / "esptool-bridge.cfg")
    import serial
    import esptool

    original_write = serial.Serial.write

    def paced_write(port, data):
        raw = bytes(data)
        total = 0
        while total < len(raw):
            chunk = raw[total : total + CHUNK_SIZE]
            written = original_write(port, chunk)
            if not written:
                raise serial.SerialTimeoutException("El puerto no acepto datos.")
            total += written
            # USB puede entregar un bloque mucho mas rapido que la UART.
            # Este limite evita desbordar el buffer de 4096 bytes del puente.
            time.sleep(written / BYTES_PER_SECOND)
        return total

    serial.Serial.write = paced_write
    tool_args = [
        "--chip", "esp32", "--port", args.port, "--baud", "115200",
        "--before", "default-reset", "--after", "no-reset",
        "--connect-attempts", "3", *args.command,
    ]
    try:
        return esptool.main(tool_args) or 0
    finally:
        serial.Serial.write = original_write
        if previous_config is None:
            os.environ.pop("ESPTOOL_CFGFILE", None)
        else:
            os.environ["ESPTOOL_CFGFILE"] = previous_config


if __name__ == "__main__":
    raise SystemExit(main())
