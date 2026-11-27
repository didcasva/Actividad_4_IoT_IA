"""Captura seis ejes por USB y verifica DHT11, continuidad y tiempos reales."""

import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import statistics
import time

from sensor_serial import open_sensor_port

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ["seq", "time_us", "ax_m_s2", "ay_m_s2", "az_m_s2", "gx_rad_s", "gy_rad_s", "gz_rad_s"]
FIRMWARE = "ruta-salud-sensors-v1"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def read_line(port):
    raw = port.readline()
    if not raw:
        return None
    require(raw.endswith(b"\n"), "Linea USB incompleta.")
    return raw.decode("ascii").strip()


def get_status(port, timeout=4, firmware=FIRMWARE):
    port.write(b"STATUS\n")
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        line = read_line(port)
        if line and line.startswith("{"):
            value = json.loads(line)
            if value.get("firmware") == firmware:
                return value
    raise RuntimeError("La S3 no responde al comando STATUS con el firmware de sensores.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True)
    parser.add_argument("--expected-firmware", default=FIRMWARE,
                        choices=[FIRMWARE, "ruta-salud-sensors-v2-espnow", "ruta-salud-sensors-v3-espnow-fomo", "ruta-salud-sensors-v4-motion-espnow", "ruta-salud-sensors-v5-environment-motion-espnow", "ruta-salud-sensors-v6-aws-edge-espnow", "ruta-salud-sensors-v7-aws-edge-espnow", "ruta-salud-sensors-v8-mcp-alarms-espnow", "ruta-salud-sensors-v10-mcp-alarms-ampoule-r3-f32-espnow"])
    parser.add_argument("--seconds", type=float, default=30)
    parser.add_argument("--label", default="diagnostico",
                        choices=["diagnostico", "reposo", "movimiento", "movimiento_suave", "agitacion"])
    parser.add_argument("--output", type=Path, default=ROOT / ".secrets" / "sensor-tests")
    args = parser.parse_args()
    if not 10 <= args.seconds <= 60:
        parser.error("Usar entre 10 y 60 segundos.")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    args.output.mkdir(parents=True, exist_ok=True)
    csv_path = args.output / f"{args.label}-{stamp}.csv"
    manifest = args.output / f"{args.label}-{stamp}.json"
    record = {"started_at_utc": datetime.now(timezone.utc).isoformat(), "port": args.port,
              "label_reported_by_operator": args.label, "requested_seconds": args.seconds,
              "status": "running", "csv_path": str(csv_path.resolve()), "snapshots": []}
    rows = []
    try:
        with open_sensor_port(args.port) as port:
            port.write(b"STREAM OFF\n")
            # Recuperar una sesion previa antes de tomar el estado inicial.
            time.sleep(0.15)
            port.reset_input_buffer()
            first = get_status(port, firmware=args.expected_firmware)
            record["initial_device"] = first
            print(json.dumps({"initial_device": first}), flush=True)
            require(first["tasks_ok"], "No arrancaron las tareas de adquisicion.")
            require(first["imu"]["ready"] and first["imu"]["last_ok"], "MPU no disponible: revisar VCC/GND/SDA8/SCL9/AD0.")
            require(first["imu"]["who_am_i"] == 0x68, "Identificador del MPU inesperado.")
            # Dar oportunidad a una lectura de DHT, incluso despues de arrancar.
            ready_deadline = time.monotonic() + 6
            while not first["dht"]["last_ok"] and time.monotonic() < ready_deadline:
                time.sleep(0.5)
                first = get_status(port, firmware=args.expected_firmware)
            record["initial_device"] = first
            require(first["dht"]["last_ok"], "DHT11 no disponible: revisar DATA4 y alimentacion.")
            port.write(b"STREAM ON\n")
            deadline = time.monotonic() + 3
            while True:
                line = read_line(port)
                if line == ",".join(FIELDS):
                    break
                require(time.monotonic() < deadline, "No llego la cabecera CSV.")
            started = time.monotonic()
            next_status = started + 1
            next_report = started + 10
            try:
                with csv_path.open("w", newline="", encoding="utf-8") as file:
                    writer = csv.writer(file)
                    writer.writerow(FIELDS)
                    while time.monotonic() - started < args.seconds:
                        now = time.monotonic()
                        if now >= next_status:
                            port.write(b"STATUS\n")
                            next_status = now + 1
                        line = read_line(port)
                        if not line:
                            continue
                        if line.startswith("{"):
                            value = json.loads(line)
                            require(value.get("firmware") == args.expected_firmware, f"Respuesta inesperada: {line}")
                            record["snapshots"].append(value)
                        else:
                            values = line.split(",")
                            require(len(values) == len(FIELDS), f"CSV incorrecto: {line}")
                            row = [int(values[0]), int(values[1]), *(float(v) for v in values[2:])]
                            require(all(math.isfinite(v) for v in row), "Datos no finitos.")
                            writer.writerow(values)
                            rows.append(row)
                        if now >= next_report:
                            print(f"Capturadas {len(rows)} muestras; {now - started:.1f} s.", flush=True)
                            next_report = now + 10
            finally:
                port.write(b"STREAM OFF\n")
            # La respuesta STOP delimita el stream; luego pedir el estado final.
            stop_deadline = time.monotonic() + 3
            while time.monotonic() < stop_deadline:
                line = read_line(port)
                if line and line.startswith("{") and json.loads(line).get("event") == "stream_stopped":
                    break
            else:
                raise RuntimeError("No se confirmo el fin del stream.")
            final = get_status(port, firmware=args.expected_firmware)
            record["final_device"] = final

        require(len(rows) >= args.seconds * 90, "Faltan muestras para la duracion solicitada.")
        intervals = [b[1] - a[1] for a, b in zip(rows, rows[1:])]
        require(all(value > 0 for value in intervals), "Tiempos repetidos o fuera de orden.")
        gaps = sum(b[0] != a[0] + 1 for a, b in zip(rows, rows[1:]))
        hz = (len(rows) - 1) * 1e6 / (rows[-1][1] - rows[0][1])
        accel_norms = [math.sqrt(sum(v * v for v in row[2:5])) for row in rows]
        gyro_norms = [math.sqrt(sum(v * v for v in row[5:8])) for row in rows]
        record["metrics"] = {"samples": len(rows), "measured_hz": hz, "sequence_gaps": gaps,
            "interval_us_min": min(intervals), "interval_us_max": max(intervals),
            "interval_us_mean": statistics.mean(intervals), "interval_us_stdev": statistics.pstdev(intervals),
            "accel_norm_mean_m_s2": statistics.mean(accel_norms), "accel_norm_min_m_s2": min(accel_norms),
            "accel_norm_max_m_s2": max(accel_norms), "gyro_norm_max_rad_s": max(gyro_norms),
            "axis_min": [min(row[i] for row in rows) for i in range(2, 8)],
            "axis_max": [max(row[i] for row in rows) for i in range(2, 8)],
            "dht_new_valid_reads": final["dht"]["ok"] - first["dht"]["ok"],
            "new_clipped_samples": final["imu"]["clipped_samples"] - first["imu"]["clipped_samples"]}
        record["csv_sha256"] = hashlib.sha256(csv_path.read_bytes()).hexdigest()
        for status in [*record["snapshots"], final]:
            require(status["boot_id"] == first["boot_id"], "La S3 se reinicio durante la prueba.")
            require(status["imu"]["read_errors"] == first["imu"]["read_errors"], "Fallo de lectura I2C.")
            require(status["imu"]["init_errors"] == first["imu"]["init_errors"], "Se reinicializo el MPU.")
            require(status["queue_drops"] == first["queue_drops"], "La cola perdio muestras.")
            require(status["usb_drops"] == first["usb_drops"], "USB perdio lineas.")
            require(status["dht"]["errors"] == first["dht"]["errors"], "El DHT tuvo lecturas fallidas.")
        require(gaps == 0, "Discontinuidad en la secuencia CSV.")
        require(98 <= hz <= 102 and max(intervals) <= 15000, "Muestreo fuera de tolerancia (98-102 Hz, maximo 15 ms).")
        require(final["imu"]["ready"] and final["imu"]["age_ms"] < 50, "MPU sin datos recientes.")
        require(final["dht"]["last_ok"] and final["dht"]["age_ms"] <= 3000, "DHT sin datos recientes.")
        require(record["metrics"]["dht_new_valid_reads"] >= int(args.seconds / 2.5) - 1, "El DHT no avanzo al ritmo esperado.")
        require(any(high > low for low, high in zip(record["metrics"]["axis_min"], record["metrics"]["axis_max"])), "Todos los ejes son constantes.")
        record["status"] = "passed"
        print(json.dumps({"status": "passed", "metrics": record["metrics"], "final_dht": final["dht"]}, indent=2), flush=True)
    except Exception as exc:
        record["status"] = "failed"
        record["error"] = str(exc)
        raise
    finally:
        record["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        manifest.write_text(json.dumps(record, indent=2), encoding="utf-8")
        print(f"Registro: {manifest.resolve()}", flush=True)


if __name__ == "__main__":
    main()
