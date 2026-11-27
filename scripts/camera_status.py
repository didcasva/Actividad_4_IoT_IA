"""Consulta INFO por el puente USB y obtiene la IP de la CAM sin mostrar claves."""

import argparse
import json
from pathlib import Path
import time

import serial

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True)
    parser.add_argument("--wait-wifi", action="store_true")
    parser.add_argument("--timeout", type=float, default=45)
    args = parser.parse_args()
    last = None
    deadline = time.monotonic() + args.timeout
    with serial.Serial(args.port, 115200, timeout=0.5, write_timeout=2) as port:
        port.dtr = True
        port.rts = True
        time.sleep(0.2)
        port.reset_input_buffer()
        next_query = 0
        while time.monotonic() < deadline:
            if time.monotonic() >= next_query:
                port.write(b"INFO\n")
                next_query = time.monotonic() + 2
            line = port.readline().strip()
            if not line.startswith(b"INFO "):
                continue
            last = json.loads(line[5:])
            (ROOT / ".secrets" / "camera-wifi-device.json").write_text(json.dumps(last, indent=2), encoding="utf-8")
            if not args.wait_wifi or last.get("wifi_connected"):
                print(json.dumps(last, ensure_ascii=False))
                if last.get("wifi_connected"):
                    print(f"URL: http://{last['ip']}/")
                return
    if last is not None:
        print(json.dumps(last, ensure_ascii=False))
        raise SystemExit("La CAM responde por UART pero no se conecto a Wi-Fi durante la espera.")
    raise SystemExit("No se recibio INFO del firmware; revisar arranque y puerto.")


if __name__ == "__main__":
    main()
