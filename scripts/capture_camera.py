"""Obtiene JPEG reales del diagnostico de CAM a traves del puente S3."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time

import serial


ROOT = Path(__file__).resolve().parents[1]


def read_line_until(port, prefix, seconds=10):
    deadline = time.monotonic() + seconds
    recent = []
    while time.monotonic() < deadline:
        line = port.readline().strip()
        if line.startswith(prefix):
            return line
        if line:
            recent.append(line.decode("utf-8", errors="replace")[:200])
            if line.startswith(b"ERROR "):
                raise RuntimeError(recent[-1])
    raise TimeoutError(f"Sin respuesta {prefix!r}. Ultimas lineas: {recent[-5:]}")


def read_exact(port, size, seconds=15):
    deadline = time.monotonic() + seconds
    data = bytearray()
    while len(data) < size and time.monotonic() < deadline:
        data.extend(port.read(size - len(data)))
    if len(data) != size:
        raise TimeoutError(f"Trama incompleta: {len(data)}/{size} bytes.")
    return bytes(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True)
    parser.add_argument("--count", type=int, default=3)
    parser.add_argument("--reinit", action="store_true", help="Reinicializar la camara antes de pedir INFO (firmware v2).")
    parser.add_argument("--output", type=Path, default=ROOT / ".secrets" / "camera-captures")
    args = parser.parse_args()
    if not 1 <= args.count <= 10:
        parser.error("count debe estar entre 1 y 10.")
    run_stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    args.output.mkdir(parents=True, exist_ok=True)
    manifest = {"started_at_utc": run_stamp, "port": args.port,
                "requested_count": args.count, "status": "started", "frames": []}
    manifest_path = args.output / f"capture-{run_stamp}.json"

    try:
        with serial.Serial(args.port, 115200, timeout=0.5, write_timeout=2) as port:
            port.dtr = True
            port.rts = True
            time.sleep(0.2)
            port.reset_input_buffer()
            port.write(b"REINIT\n" if args.reinit else b"INFO\n")
            info_line = read_line_until(port, b"INFO ")
            info = json.loads(info_line[5:])
            manifest["device"] = info
            print(json.dumps(info, ensure_ascii=False))
            if info.get("firmware") not in {"ruta-salud-camera-diag-v1", "ruta-salud-camera-diag-v2"}:
                raise RuntimeError("El puerto no responde con el diagnostico esperado.")
            if not info.get("camera_ready"):
                raise RuntimeError(f"La camara no inicializo: {info}")
            manifest["status"] = "capturing"

            for index in range(args.count):
                port.write(b"SNAP\n")
                header = read_line_until(port, b"FRAME ")
                size = int(header.split()[1])
                if not 4 <= size <= 200000:
                    raise RuntimeError(f"Tamano de JPEG inesperado: {size}")
                jpeg = read_exact(port, size, seconds=30)
                if read_exact(port, len(b"\nEND_FRAME\n")) != b"\nEND_FRAME\n":
                    raise RuntimeError("Delimitador de fin de imagen incorrecto.")
                if not (jpeg.startswith(b"\xff\xd8") and jpeg.endswith(b"\xff\xd9")):
                    raise RuntimeError("La trama no tiene delimitadores JPEG validos.")
                frame_path = args.output / f"camera-{run_stamp}-{index + 1}.jpg"
                frame_path.write_bytes(jpeg)
                manifest["frames"].append({
                    "path": str(frame_path.resolve()), "bytes": size,
                    "sha256": hashlib.sha256(jpeg).hexdigest(),
                    "captured_at_utc": datetime.now(timezone.utc).isoformat(),
                })
                manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
                print(f"JPEG {index + 1}/{args.count}: {size} bytes -> {frame_path}")
                if index + 1 < args.count:
                    time.sleep(1)
        manifest["status"] = "complete"
    except Exception as error:
        manifest["status"] = "failed"
        manifest["error"] = str(error)
        raise
    finally:
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Registro: {manifest_path}")


if __name__ == "__main__":
    main()
