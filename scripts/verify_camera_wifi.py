"""Verifica estado, pagina y JPEG reales por HTTP, sin usar UART."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time
from urllib.request import Request, urlopen
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def get(base, route):
    request = Request(base + route, headers={"Cache-Control": "no-cache", "User-Agent": "RutaSalud-Camera-Test/1"})
    with urlopen(request, timeout=65) as response:
        return response.read(), dict(response.headers)


def jpeg_size(data):
    require(data.startswith(b"\xff\xd8") and data.endswith(b"\xff\xd9"), "Marcadores JPEG invalidos.")
    offset = 2
    while offset < len(data):
        if data[offset] != 0xff:
            offset += 1
            continue
        while offset < len(data) and data[offset] == 0xff:
            offset += 1
        require(offset < len(data), "Marcador JPEG incompleto.")
        marker = data[offset]
        offset += 1
        if marker in {0xd8, 0xd9, 0x01, *range(0xd0, 0xd8)}:
            continue
        require(offset + 2 <= len(data), "Segmento JPEG incompleto.")
        length = int.from_bytes(data[offset:offset+2], "big")
        require(length >= 2 and offset + length <= len(data), "Longitud JPEG invalida.")
        if marker in {0xc0, 0xc1, 0xc2, 0xc3, 0xc5, 0xc6, 0xc7, 0xc9, 0xca, 0xcb, 0xcd, 0xce, 0xcf}:
            require(length >= 8, "Cabecera de dimensiones incompleta.")
            return int.from_bytes(data[offset+5:offset+7], "big"), int.from_bytes(data[offset+3:offset+5], "big")
        offset += length
    raise RuntimeError("No se encontraron dimensiones JPEG.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--expected-firmware", default="ruta-salud-camera-wifi-v2",
                        choices=["ruta-salud-camera-wifi-v2", "ruta-salud-camera-wifi-v3-espnow", "ruta-salud-camera-wifi-v4-espnow", "ruta-salud-camera-wifi-v5-uxga-espnow", "ruta-salud-camera-wifi-v6-uxga-espnow", "ruta-salud-camera-wifi-v7-uxga-espnow", "ruta-salud-camera-wifi-v8-uxga-espnow", "ruta-salud-camera-wifi-v9-uxga-fomo-v5-espnow", "ruta-salud-camera-wifi-v10-uxga-fomo-v5-espnow", "ruta-salud-camera-wifi-v11-uxga-fomo-v5-espnow"])
    parser.add_argument("--width", type=int, default=320)
    parser.add_argument("--height", type=int, default=240)
    parser.add_argument("--samples", type=int, default=3)
    parser.add_argument("--interval", type=float, default=2)
    parser.add_argument("--output", type=Path, default=ROOT / ".secrets" / "camera-wifi-tests")
    args = parser.parse_args()
    if not 1 <= args.samples <= 20 or not 0 <= args.interval <= 10:
        parser.error("samples: 1-20; interval: 0-10 segundos.")
    if (args.width, args.height) not in {(320, 240), (1600, 1200)}:
        parser.error("Resolucion admitida: 320x240 o 1600x1200.")
    parsed = urlsplit(args.url)
    if parsed.scheme != "http" or not parsed.netloc or parsed.username or parsed.password or parsed.path not in {"", "/"}:
        parser.error("Indicar la URL HTTP de la camara, sin rutas ni credenciales.")
    base = args.url.rstrip("/")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    args.output.mkdir(parents=True, exist_ok=True)
    record = {"started_at_utc": stamp, "url": base, "requested_count": args.samples,
              "transport": "HTTP over Wi-Fi", "status": "running", "frames": []}
    manifest = args.output / f"wifi-test-{stamp}.json"
    try:
        first = json.loads(get(base, "/status")[0])
        require(first.get("firmware") == args.expected_firmware, "Firmware inesperado.")
        require(first.get("wifi_connected") and first.get("camera_ready"), "Wi-Fi o camara no disponibles.")
        require(first.get("sensor_pid") == 38, "Sensor distinto al OV2640 comprobado.")
        record["initial_device"] = first
        page, _ = get(base, "/")
        require(b"Tomar foto" in page and b"Descargar foto" in page, "La pagina local no corresponde a la camara.")
        record["page_verified"] = True
        last_capture_number = first["frames_ok"]
        for index in range(args.samples):
            jpeg, headers = get(base, f"/capture?t={time.time_ns()}")
            normalized = {key.lower(): value for key, value in headers.items()}
            require(normalized.get("content-type", "").startswith("image/jpeg"), "Tipo de contenido incorrecto.")
            require("no-store" in normalized.get("cache-control", ""), "La captura permite cache.")
            require(int(normalized.get("content-length", -1)) == len(jpeg), "Longitud HTTP incompleta.")
            number = int(normalized.get("x-capture-number", -1))
            require(number > last_capture_number, "La numeracion de capturas no avanza.")
            last_capture_number = number
            width, height = jpeg_size(jpeg)
            require((width, height) == (args.width, args.height), "Resolucion inesperada.")
            path = args.output / f"wifi-{stamp}-{index+1}.jpg"
            path.write_bytes(jpeg)
            current = json.loads(get(base, "/status")[0])
            require(current["boot_id"] == first["boot_id"], "La camara se reinicio durante la prueba.")
            require(current["frames_failed"] == first["frames_failed"], "La camara reporto fallos de captura.")
            record["frames"].append({"path": str(path.resolve()), "bytes": len(jpeg),
                "width": width, "height": height, "capture_number": number,
                "sha256": hashlib.sha256(jpeg).hexdigest(),
                "received_at_utc": datetime.now(timezone.utc).isoformat()})
            record["final_device"] = current
            manifest.write_text(json.dumps(record, indent=2), encoding="utf-8")
            print(f"HTTP JPEG {index+1}/{args.samples}: {len(jpeg)} bytes, {width}x{height}, captura {number}")
            if index+1 < args.samples:
                time.sleep(args.interval)
        require(record["final_device"]["frames_ok"] >= first["frames_ok"] + args.samples, "Conteo de imagenes incorrecto.")
        record["status"] = "complete"
        record["same_boot_id"] = True
    except Exception as error:
        record["status"] = "failed"
        record["error"] = str(error)
        raise
    finally:
        manifest.write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(f"Prueba correcta. URL: {base}; registro: {manifest}")


if __name__ == "__main__":
    main()
