"""Captura lecturas DHT11 nuevas por USB, sin duplicar valores por sondeo."""
import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import time

from sensor_serial import open_sensor_port
from verify_espnow import command

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ["boot_id", "dht_ok", "time_us", "temperature_c", "humidity_pct"]


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def check_status(status, initial):
    require(status["firmware"] == initial["firmware"] and status["boot_id"] == initial["boot_id"], "Reinicio o firmware distinto.")
    require(status["tasks_ok"] and status["dht"]["last_ok"] and status["dht"]["age_ms"] < 3000, "DHT sin lectura reciente valida.")
    for key in ("errors",):
        require(status["dht"][key] == initial["dht"][key], "Nueva lectura DHT fallida.")
    for key in ("read_errors", "init_errors"):
        require(status["imu"][key] == initial["imu"][key], "Error nuevo del MPU.")
    for key in ("queue_drops", "usb_drops"):
        require(status[key] == initial[key], "Perdida nueva de datos.")
    m, previous = status["motion"], initial["motion"]
    require(m["ready"] and m["valid"] and m["heap_integrity"], "Modelo de movimiento no disponible.")
    for key in ("errors", "queue_drops", "window_resets", "stale_windows"):
        require(m[key] == previous[key], "Error nuevo del modelo de movimiento.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="COM4")
    parser.add_argument("--seconds", type=int, default=180)
    parser.add_argument("--split", choices=["training", "calibration", "testing"], required=True)
    parser.add_argument("--label", choices=["habitual", "cambio_controlado", "recuperacion"], required=True)
    parser.add_argument("--expected-firmware", default="ruta-salud-sensors-v7-aws-edge-espnow")
    parser.add_argument("--output", type=Path, default=ROOT/".secrets/environment-data/raw")
    args = parser.parse_args()
    require(20 <= args.seconds <= 600, "Duracion permitida: 20-600 s.")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    folder = args.output/args.split
    folder.mkdir(parents=True, exist_ok=True)
    path = folder/f"{args.label}-{stamp}.csv"
    manifest = path.with_suffix(".json")
    record = dict(started_at_utc=datetime.now(timezone.utc).isoformat(), status="running",
                  split=args.split, label_reported_by_operator=args.label, requested_seconds=args.seconds,
                  csv_path=str(path.resolve()), snapshots=[], synthetic_data=False)
    rows = []
    try:
        with open_sensor_port(args.port) as port:
            command(port, "STREAM OFF")
            initial = command(port, "STATUS")
            record["initial_device"] = initial
            require(initial["firmware"] == args.expected_firmware, "Firmware inesperado.")
            check_status(initial, initial)
            last_ok = initial["dht"]["ok"]
            start = time.monotonic()
            report = start + 30
            with path.open("w", newline="", encoding="utf-8") as file:
                writer = csv.writer(file)
                writer.writerow(FIELDS)
                while time.monotonic() - start < args.seconds:
                    status = command(port, "STATUS")
                    check_status(status, initial)
                    dht = status["dht"]
                    if dht["ok"] != last_ok:
                        if "environment" in status and status["environment"]["source_read_id"] != dht["ok"]:
                            continue # A DHT update can occur between the two status snapshots.
                        require(dht["ok"] == last_ok + 1, "Se omitio una lectura DHT.")
                        require(all(math.isfinite(dht[k]) for k in ("temperature_c", "humidity_pct")), "Dato no finito.")
                        row = [status["boot_id"], dht["ok"], dht["time_us"], dht["temperature_c"], dht["humidity_pct"]]
                        if rows:
                            require(2_400_000 <= row[2] - rows[-1][2] <= 2_600_000, "Intervalo DHT fuera de tolerancia.")
                        writer.writerow(row)
                        file.flush()
                        rows.append(row)
                        record["snapshots"].append(status)
                        last_ok = dht["ok"]
                    if time.monotonic() >= report:
                        print(f"{time.monotonic()-start:.0f} s: {len(rows)} lecturas nuevas; {dht['temperature_c']:.1f} C, {dht['humidity_pct']:.1f} %RH.", flush=True)
                        report += 30
                    time.sleep(.25)
            final = command(port, "STATUS")
            check_status(final, initial)
            record["final_device"] = final
        require(len(rows) >= int(args.seconds / 2.5) - 2, "Faltan lecturas nuevas.")
        record["metrics"] = dict(samples=len(rows), unique_temperature_values=len({r[3] for r in rows}),
            unique_humidity_values=len({r[4] for r in rows}), temperature_min=min(r[3] for r in rows),
            temperature_max=max(r[3] for r in rows), humidity_min=min(r[4] for r in rows), humidity_max=max(r[4] for r in rows))
        record["status"] = "passed"
        print(json.dumps({"status":"passed", "metrics":record["metrics"]},indent=2),flush=True)
    except Exception as exc:
        record["status"] = "failed"
        record["error"] = str(exc)
        raise
    finally:
        record["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        if path.exists():
            record["csv_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        manifest.write_text(json.dumps(record,indent=2)+"\n",encoding="utf-8")
        print(f"Registro: {manifest.resolve()}",flush=True)


if __name__ == "__main__":
    main()
