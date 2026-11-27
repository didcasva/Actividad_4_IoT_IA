"""Evalua capturas reservadas sin modificar el modelo ni su umbral."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import math
from pathlib import Path

from environment_model import disjoint, load_capture, load_model, predict, require

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=ROOT/".secrets/environment-model-v1.json")
    parser.add_argument("--capture", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    model = load_model(args.model)
    capture, rows, source = load_capture(args.capture)
    require(capture["split"] == "testing", "La evaluacion debe usar testing reservado.")
    disjoint([*model["training_sources"],source])
    observations = []
    embedded_matches = 0
    for row, snapshot in zip(rows,capture["snapshots"],strict=True):
        result = predict(model,row["temperature_c"],row["humidity_pct"])
        observations.append(dict(**row,**result))
        if "environment" in snapshot:
            device = snapshot["environment"]
            require(device["ready"] and device["valid"] and device["errors"] == 0, "Modelo ambiental no disponible en la S3.")
            require(device["model_sha256"] == model["model_sha256"] and device["source_read_id"] == row["dht_ok"], "Modelo o lectura de otro analisis.")
            require(device["time_us"] == row["time_us"], "Timestamp del modelo distinto de la lectura.")
            require(device["label"] == result["label"] and math.isclose(device["anomaly_score"],result["anomaly_score"],rel_tol=2e-4,abs_tol=1e-5), "Discrepancia entre Python y el firmware.")
            embedded_matches += 1
    counts = Counter(o["label"] for o in observations)
    label = capture["label_reported_by_operator"]
    report = dict(evaluated_at_utc=datetime.now(timezone.utc).isoformat(),model_sha256=model["model_sha256"],
                  status="evaluated",source=source,operator_condition=label,training_reused=False,
                  predictions=dict(counts),samples=len(rows),embedded_predictions_matched=embedded_matches,
                  score_min=min(o["anomaly_score"] for o in observations),score_max=max(o["anomaly_score"] for o in observations),
                  observations=observations,accuracy_claim=False,
                  limitations="One short session; consecutive DHT measurements are correlated. Controlled exposure includes sensor response and transitions.")
    if label == "habitual":
        report["false_alarm_fraction"] = counts["atipico"] / len(rows)
    elif label == "recuperacion":
        report["habitual_fraction_during_recovery"] = counts["habitual"] / len(rows)
        normal = next((o for o in observations if o["label"] == "habitual"), None)
        report["seconds_to_first_habitual_from_capture_start"] = None if normal is None else (normal["time_us"]-capture["initial_device"]["uptime_ms"]*1000)/1e6
    elif label == "cambio_controlado":
        report["atypical_fraction_during_controlled_exposure"] = counts["atipico"] / len(rows)
        atypical = next((o for o in observations if o["label"] == "atipico"), None)
        report["seconds_to_first_atypical_from_capture_start"] = None if atypical is None else (atypical["time_us"]-capture["initial_device"]["uptime_ms"]*1000)/1e6
    output = args.output or args.capture.with_name(args.capture.stem+"-evaluation.json")
    require(not output.exists(), "Conservar la evaluacion existente.")
    output.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k != "observations"},indent=2),flush=True)
    print(f"Evaluacion: {output.resolve()}",flush=True)


if __name__ == "__main__":
    main()
