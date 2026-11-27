"""Exporta capturas reales verificadas del MPU a JSON de Edge Impulse, sin subir datos."""

import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLASSES = ("reposo", "movimiento_suave", "agitacion")
SPLITS = ("training", "testing")
FIELDS = ("seq", "time_us", "ax_m_s2", "ay_m_s2", "az_m_s2", "gx_rad_s", "gy_rad_s", "gz_rad_s")
SENSORS = [{"name": axis, "units": unit} for axis, unit in
           [("accX", "m/s2"), ("accY", "m/s2"), ("accZ", "m/s2"),
            ("gyrX", "rad/s"), ("gyrY", "rad/s"), ("gyrZ", "rad/s")]]
FORMAT_SOURCE = "https://docs.edgeimpulse.com/tools/specifications/data-acquisition/json-cbor"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def load_capture(path):
    record = json.loads(path.read_text(encoding="utf-8"))
    require(record["status"] == "passed", f"Captura no aprobada: {path.name}")
    label = record["label_reported_by_operator"]
    require(label in CLASSES, f"Etiqueta no autorizada para este dataset: {label}")
    csv_path = path.with_suffix(".csv")
    raw = csv_path.read_bytes()
    require(digest(raw) == record["csv_sha256"], f"CSV modificado: {csv_path.name}")
    with csv_path.open(newline="", encoding="utf-8") as source:
        reader = csv.reader(source)
        require(tuple(next(reader)) == FIELDS, "Ejes/unidades distintos de los esperados.")
        rows = [[int(v[0]), int(v[1]), *map(float, v[2:])] for v in reader]
    require(len(rows) >= 1000 and all(len(r) == 8 for r in rows), "Captura demasiado corta o incompleta.")
    require(all(math.isfinite(v) for r in rows for v in r[2:]), "Valores no finitos.")
    intervals = [b[1] - a[1] for a, b in zip(rows, rows[1:])]
    require(all(b[0] == a[0] + 1 for a, b in zip(rows, rows[1:])), "Perdida de muestras.")
    require(min(intervals) > 0 and max(intervals) <= 15000, "Intervalos fuera de tolerancia.")
    hz = (len(rows)-1)*1e6/(rows[-1][1]-rows[0][1])
    require(98 <= hz <= 102, "Frecuencia incompatible con 100 Hz.")
    first, last = record["initial_device"], record["final_device"]
    require(first["boot_id"] == last["boot_id"], "Reinicio durante la captura.")
    for field in ("read_errors", "init_errors"):
        require(first["imu"][field] == last["imu"][field], "Errores de adquisicion del MPU.")
    for field in ("queue_drops", "usb_drops"):
        require(first[field] == last[field], "Perdidas de cola/USB.")
    values = [r[2:] for r in rows]
    # Rangos configurados en el firmware: +/-2 g y +/-250 grados/s.
    clipped = sum(any(abs(v) >= 19.60 for v in r[:3]) or
                  any(abs(v) >= 4.36 for v in r[3:]) for r in values)
    require(clipped/len(values) <= .01,
            f"{path.name}: {clipped}/{len(values)} muestras saturadas; repetir con menor amplitud.")
    return record, values, {"samples": len(rows), "measured_hz": hz,
                            "boot_id": first["boot_id"], "first_seq": rows[0][0], "last_seq": rows[-1][0],
                            "interval_min_us": min(intervals), "interval_max_us": max(intervals),
                            "clipped_rows": clipped, "csv_sha256": digest(raw)}


def prepare(raw_root, output, seconds=10, require_complete=False):
    samples_per_clip = seconds*100
    entries, seen = [], {}
    counts = {split: Counter() for split in SPLITS}
    for split in SPLITS:
        for capture in sorted((raw_root/split).glob("*.json")):
            record, values, metrics = load_capture(capture)
            label = record["label_reported_by_operator"]
            group = capture.stem
            for previous in entries:
                other = previous["metrics"]
                same_boot = metrics["boot_id"] == other["boot_id"]
                overlaps = max(metrics["first_seq"], other["first_seq"]) <= min(metrics["last_seq"], other["last_seq"])
                require(not (same_boot and overlaps), f"Capturas con muestras compartidas: {group}, {previous['capture_group']}")
            full_hash = digest(json.dumps(values, separators=(",", ":")).encode())
            require(full_hash not in seen, f"Grabacion duplicada: {group}, anterior {seen.get(full_hash)}")
            seen[full_hash] = split
            clips = []
            for index, start in enumerate(range(0, len(values)-samples_per_clip+1, samples_per_clip)):
                selected = values[start:start+samples_per_clip]
                document = {"protected": {"ver": "v1", "alg": "none"}, "signature": "00",
                            "payload": {"device_name": "7c:0c:5f:5b:14:fc",
                                        "device_type": "ESP32-S3-MPU6050",
                                        "interval_ms": 10, "sensors": SENSORS, "values": selected}}
                name = f"{label}.{group}.{index:02d}.json"
                target = output/split/name
                data = json.dumps(document, separators=(",", ":"), allow_nan=False).encode()
                if target.exists():
                    require(target.read_bytes() == data, f"Exportacion existente distinta: {target}")
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(data)
                clips.append({"path": str(target.resolve()), "sha256": digest(data),
                              "start_sample": start, "samples": len(selected)})
            counts[split][label] += len(clips)
            entries.append({"split": split, "label": label, "capture_group": group,
                            "source_manifest": str(capture.resolve()), "metrics": metrics,
                            "nominal_export_interval_ms": 10, "resampled": False,
                            "discarded_tail_samples": len(values)%samples_per_clip, "clips": clips})
    missing = [f"{split}/{label}" for split in SPLITS for label in CLASSES if not counts[split][label]]
    manifest = {"created_at_utc": datetime.now(timezone.utc).isoformat(),
                "status": "ready_for_initial_training" if not missing else "collecting",
                "classes": CLASSES, "sensors": SENSORS, "sample_hz": 100,
                "clip_seconds": seconds, "grouping": "Una grabacion completa pertenece a un unico split",
                "test_data_independent_recordings": bool(counts["testing"]), "missing": missing,
                "counts": {split: dict(counts[split]) for split in SPLITS}, "captures": entries,
                "format_source": FORMAT_SOURCE, "uploaded": False, "trained": False,
                "accuracy_claim": False}
    output.mkdir(parents=True, exist_ok=True)
    (output/"motion-dataset.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")
    require(not require_complete or not missing, f"Faltan grabaciones: {', '.join(missing)}")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=ROOT/".secrets/motion-data/raw")
    parser.add_argument("--output", type=Path, default=ROOT/".secrets/motion-data/edge-impulse")
    parser.add_argument("--clip-seconds", type=int, choices=(5, 10), default=10)
    parser.add_argument("--require-complete", action="store_true")
    args = parser.parse_args()
    result = prepare(args.raw, args.output, args.clip_seconds, args.require_complete)
    print(json.dumps({k: result[k] for k in ("status", "counts", "missing", "uploaded", "trained")}, ensure_ascii=False))
    print(f"Manifiesto: {(args.output/'motion-dataset.json').resolve()}")


if __name__ == "__main__":
    main()
