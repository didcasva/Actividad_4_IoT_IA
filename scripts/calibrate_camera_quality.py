"""Prueba JPEG 0..12 a 1600x1200 y guarda el primer valor con tres fotos validas."""
import argparse
from datetime import datetime, timezone
import hashlib
from io import BytesIO
from http.client import IncompleteRead
import json
from pathlib import Path
import time
from urllib.parse import urlencode, urlsplit
from urllib.error import HTTPError, URLError
from urllib.request import build_opener, ProxyHandler, Request
from PIL import Image, ImageStat

ROOT = Path(__file__).resolve().parents[1]
OPENER = build_opener(ProxyHandler({}))


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def fetch(url, form=None):
    request = Request(url, data=None if form is None else urlencode(form).encode("ascii"),
                      headers={"Cache-Control": "no-cache"})
    with OPENER.open(request, timeout=65) as response:
        data = response.read()
        return data, dict(response.headers)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    args = parser.parse_args()
    parsed = urlsplit(args.url)
    if parsed.scheme != "http" or not parsed.netloc or parsed.username or parsed.password or parsed.path not in {"", "/"}:
        parser.error("Usar la URL HTTP local de la CAM.")
    base = args.url.rstrip("/")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    output = ROOT / ".secrets" / "camera-quality-tests" / stamp
    output.mkdir(parents=True, exist_ok=True)
    manifest = output / "quality-test.json"
    record = {"started_at_utc": datetime.now(timezone.utc).isoformat(), "url": base,
              "status": "running", "attempts": []}
    try:
        first = json.loads(fetch(base+"/status")[0])
        require(first.get("firmware") in {"ruta-salud-camera-wifi-v7-uxga-espnow", "ruta-salud-camera-wifi-v8-uxga-espnow"}, "Firmware sin ajuste de calidad corregido.")
        require(first["espnow"]["mac"] == "58:2a:bd:79:70:c8", "No es la CAM identificada.")
        record["initial_device"] = first
        for quality, clock in [(q, c) for q in range(13) for c in (20, 10)]:
            attempt = {"jpeg_quality": quality, "xclk_mhz": clock, "frames": [], "status": "running"}
            record["attempts"].append(attempt)
            try:
                configured = json.loads(fetch(base+"/quality", {"value": quality, "clock_mhz": clock})[0])
                require(configured["camera_ready"] and configured["jpeg_quality"] == quality, "No se aplico el perfil.")
                if configured["boot_id"] != first["boot_id"]:
                    raise ConnectionError("La CAM se reinicio durante el ajuste.")
                attempt["configured_device"] = configured
                for index in range(3):
                    started = time.monotonic()
                    raw, headers = fetch(base+f"/capture?t={time.time_ns()}")
                    lower = {k.lower(): v for k, v in headers.items()}
                    require(int(lower.get("content-length", -1)) == len(raw), "JPEG incompleto por HTTP.")
                    with Image.open(BytesIO(raw)) as image:
                        require(image.format == "JPEG" and image.size == (1600, 1200), "Formato o resolucion incorrectos.")
                        image.verify()
                    with Image.open(BytesIO(raw)) as image:
                        image.load()
                        luminance = ImageStat.Stat(image.convert("L")).mean[0]
                    path = output / f"quality-{quality}-clock-{clock}-{index+1}.jpg"
                    path.write_bytes(raw)
                    attempt["frames"].append({"path": str(path.resolve()), "bytes": len(raw),
                        "seconds": time.monotonic()-started, "width": 1600, "height": 1200,
                        "sha256": hashlib.sha256(raw).hexdigest(), "mean_luminance": luminance})
                    print(f"JPEG {quality}, XCLK {clock}: foto {index+1}/3, {len(raw)} bytes, 1600x1200 decodificada.", flush=True)
                final = json.loads(fetch(base+"/status")[0])
                require(final["boot_id"] == first["boot_id"], "La CAM se reinicio.")
                require(final["quality_failures"] == 0 and final["quality_valid_frames"] >= 3, "Hubo fallos en este perfil.")
                saved = json.loads(fetch(base+"/quality/save", {})[0])
                require(saved["quality_saved"] and saved["jpeg_quality"] == quality and saved["xclk_mhz"] == clock, "No se guardo el perfil comprobado.")
                attempt["status"] = "passed"
                record.update(status="passed", selected_quality=quality, selected_clock_mhz=clock, final_device=saved)
                print(f"Calidad {quality}, XCLK {clock} comprobados y guardados para los siguientes arranques.", flush=True)
                break
            except Exception as error:
                attempt.update(status="failed", error=str(error))
                try:
                    attempt["failed_device"] = json.loads(fetch(base+"/status")[0])
                except Exception as status_error:
                    attempt["status_error"] = str(status_error)
                print(f"JPEG {quality}, XCLK {clock}: fallo ({error}); se probara el siguiente perfil.", flush=True)
                failed_device = attempt.get("failed_device", {})
                if failed_device and not failed_device.get("camera_ready"):
                    raise RuntimeError("El controlador no esta listo; el ensayo no representa un fallo de calidad JPEG.") from error
                if isinstance(error, HTTPError) and error.code != 503:
                    raise
                if not isinstance(error, HTTPError) and isinstance(error, (URLError, TimeoutError, ConnectionError, IncompleteRead)):
                    raise
            finally:
                manifest.write_text(json.dumps(record, indent=2), encoding="utf-8")
        require(record["status"] == "passed", "Ningun perfil JPEG 0..12 completo las tres fotos.")
    except Exception as error:
        record.update(status="failed", error=str(error))
        raise
    finally:
        record["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        manifest.write_text(json.dumps(record, indent=2), encoding="utf-8")
        print(f"Registro: {manifest.resolve()}", flush=True)


if __name__ == "__main__":
    main()
