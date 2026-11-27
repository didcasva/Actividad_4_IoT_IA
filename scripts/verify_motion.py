"""Observa inferencias reales de la S3 durante una accion preparada por el operador."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import statistics
import time

from sensor_serial import open_sensor_port
from verify_espnow import command

ROOT = Path(__file__).resolve().parents[1]
FIRMWARE = "ruta-salud-sensors-v4-motion-espnow"
LABELS = ("agitacion", "movimiento_suave", "reposo")


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="COM4")
    parser.add_argument("--expected", choices=["diagnostico", *LABELS], required=True)
    parser.add_argument("--seconds", type=int, default=20)
    parser.add_argument("--expected-firmware", default=FIRMWARE,
                        choices=[FIRMWARE, "ruta-salud-sensors-v5-environment-motion-espnow", "ruta-salud-sensors-v6-aws-edge-espnow", "ruta-salud-sensors-v7-aws-edge-espnow", "ruta-salud-sensors-v8-mcp-alarms-espnow", "ruta-salud-sensors-v10-mcp-alarms-ampoule-r3-f32-espnow"])
    args = parser.parse_args()
    require(10 <= args.seconds <= 60, "Duracion permitida: 10-60 s.")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    folder = ROOT/".secrets/motion-live-tests"/f"{args.expected}-{stamp}"
    folder.mkdir(parents=True)
    record = dict(started_at_utc=stamp, expected_by_operator=args.expected, status="running",
                  observations=[], project_id=1175229, training_round=2, accuracy_claim=False)
    try:
        with open_sensor_port(args.port) as port:
            command(port, "STREAM OFF")
            first = command(port, "STATUS")
            record["initial_device"] = first
            require(first["firmware"] == args.expected_firmware, "Firmware inesperado.")
            start_seq = first["imu"]["seq"]
            seen = set()
            deadline = time.monotonic() + args.seconds + 3
            next_report = time.monotonic() + 10
            while time.monotonic() < deadline:
                status = command(port, "STATUS")
                require(status["boot_id"] == first["boot_id"], "Reinicio durante la prueba.")
                m = status["motion"]
                require(m["ready"] and m["project_id"] == 1175229 and m["variant"] == "int8", "Modelo no disponible.")
                require(m["heap_integrity"] and m["last_error"] == 0, "Error de inferencia o memoria.")
                for key in ("errors", "queue_drops", "window_resets", "stale_windows"):
                    require(m[key] == first["motion"][key], f"Nuevo error de movimiento: {key}.")
                require(status["imu"]["read_errors"] == first["imu"]["read_errors"] and
                        status["imu"]["init_errors"] == first["imu"]["init_errors"], "Error nuevo del MPU.")
                require(status["dht"]["errors"] == first["dht"]["errors"], "Error nuevo del DHT.")
                require(status["usb_drops"] == first["usb_drops"] and status["queue_drops"] == first["queue_drops"], "Perdida de datos USB.")
                if m["valid"] and m["first_seq"] > start_seq and m["last_seq"] not in seen:
                    require(m["last_seq"] - m["first_seq"] == 199, "Ventana de longitud incorrecta.")
                    require(1_975_000 <= m["last_time_us"] - m["first_time_us"] <= 2_005_000, "Ventana temporal incorrecta.")
                    require(m["total_us"] > 0 and m["total_us"] < 500_000 and m["age_ms"] < 1000, "Inferencia fuera de ritmo.")
                    probs = m["probabilities"]
                    require(set(probs) == set(LABELS) and all(math.isfinite(v) and 0 <= v <= 1 for v in probs.values()), "Probabilidades incorrectas.")
                    require(.98 <= sum(probs.values()) <= 1.02, "Salida softmax inconsistente.")
                    winner = max(probs, key=probs.get)
                    label = winner if probs[winner] >= m["threshold"] else "uncertain"
                    require(m["label"] == label, "Etiqueta no corresponde al modelo y umbral exportados.")
                    seen.add(m["last_seq"])
                    record["observations"].append(m)
                if time.monotonic() >= next_report:
                    print(f"{len(seen)} ventanas nuevas: {dict(Counter(o['label'] for o in record['observations']))}", flush=True)
                    next_report += 10
                time.sleep(.15)
            final = command(port, "STATUS")
            record["final_device"] = final
        observations = record["observations"]
        require(len(observations) >= args.seconds * 1.5, "Faltan inferencias nuevas.")
        require(final["dht"]["ok"] > first["dht"]["ok"], "DHT sin avance.")
        counts = Counter(o["label"] for o in observations)
        record["metrics"] = dict(windows=len(observations), labels=dict(counts),
            mean_total_us=statistics.mean(o["total_us"] for o in observations),
            max_total_us=max(o["total_us"] for o in observations),
            min_worker_stack_free_bytes=min(o["worker_stack_free_bytes"] for o in observations),
            min_free_heap=min(o["free_heap"] for o in observations))
        if args.expected != "diagnostico":
            record["metrics"]["operator_label_agreement"] = counts[args.expected] / len(observations)
        record["status"] = "runtime_passed"
        print(json.dumps({"status":record["status"], "metrics":record["metrics"]},indent=2),flush=True)
    except Exception as exc:
        record["status"] = "failed"
        record["error"] = str(exc)
        raise
    finally:
        record["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        target = folder/"motion-test.json"
        target.write_text(json.dumps(record,indent=2)+"\n",encoding="utf-8")
        print(f"Registro: {target.resolve()}",flush=True)


if __name__ == "__main__":
    main()
