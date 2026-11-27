"""Entrenamiento y puntuacion reproducibles de un modelo gaussiano de dos variables."""
import csv
import hashlib
import json
import math
from pathlib import Path
import statistics

FIELDS = ["boot_id", "dht_ok", "time_us", "temperature_c", "humidity_pct"]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load_capture(path):
    path = Path(path)
    manifest = json.loads(path.read_text(encoding="utf-8"))
    require(manifest["status"] == "passed" and manifest["synthetic_data"] is False, "Captura no aprobada o no fisica.")
    csv_path = Path(manifest["csv_path"])
    digest = hashlib.sha256(csv_path.read_bytes()).hexdigest()
    require(digest == manifest["csv_sha256"], "CSV alterado despues de capturar.")
    with csv_path.open(newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        require(reader.fieldnames == FIELDS, "Esquema o unidades inesperados.")
        rows = [dict(boot_id=r["boot_id"], dht_ok=int(r["dht_ok"]), time_us=int(r["time_us"]),
                     temperature_c=float(r["temperature_c"]), humidity_pct=float(r["humidity_pct"])) for r in reader]
    require(rows and len(rows) == manifest["metrics"]["samples"], "Conteo inconsistente.")
    first, final = manifest["initial_device"], manifest["final_device"]
    require(first["boot_id"] == final["boot_id"], "Reinicio durante la captura.")
    for row in rows:
        require(row["boot_id"] == first["boot_id"], "Datos de otro arranque.")
        require(first["dht"]["ok"] < row["dht_ok"] <= final["dht"]["ok"], "Lectura fuera de la captura.")
        require(math.isfinite(row["temperature_c"]) and 0 <= row["temperature_c"] <= 50, "Temperatura invalida.")
        require(math.isfinite(row["humidity_pct"]) and 0 <= row["humidity_pct"] <= 100, "Humedad invalida.")
    for a, b in zip(rows, rows[1:]):
        require(b["dht_ok"] == a["dht_ok"] + 1 and 2_400_000 <= b["time_us"]-a["time_us"] <= 2_600_000, "Lecturas discontinuas.")
    for key in ("errors",):
        require(first["dht"][key] == final["dht"][key], "Errores nuevos del DHT.")
    return manifest, rows, dict(manifest=str(path.resolve()), csv_path=str(csv_path.resolve()), csv_sha256=digest,
                               boot_id=first["boot_id"], first_dht_ok=rows[0]["dht_ok"], last_dht_ok=rows[-1]["dht_ok"],
                               first_time_us=rows[0]["time_us"], last_time_us=rows[-1]["time_us"], samples=len(rows))


def disjoint(records):
    for i, a in enumerate(records):
        for b in records[i+1:]:
            if a["boot_id"] == b["boot_id"]:
                require(a["last_dht_ok"] < b["first_dht_ok"] or b["last_dht_ok"] < a["first_dht_ok"], "Muestras compartidas entre capturas.")
                require(a["last_time_us"] < b["first_time_us"] or b["last_time_us"] < a["first_time_us"], "Tiempos solapados entre capturas.")
            require(a["csv_sha256"] != b["csv_sha256"], "CSV duplicado entre capturas.")


def fit(rows, config):
    require(config["features"] == FIELDS[-2:], "Orden de variables inesperado.")
    require(len(rows) >= config["minimum_training_readings"], "Faltan lecturas reales para entrenar.")
    points = [(r["temperature_c"], r["humidity_pct"]) for r in rows]
    require(len(set(points)) >= 2, "Toda la captura es constante: ampliar datos antes de entrenar.")
    center = [statistics.mean(p[i] for p in points) for i in range(2)]
    covariance = [[sum((p[i]-center[i])*(p[j]-center[j]) for p in points)/(len(points)-1) for j in range(2)] for i in range(2)]
    reg = config["regularization_std"]
    require(len(reg) == 2 and all(math.isfinite(v) and v > 0 for v in reg), "Regularizacion invalida.")
    effective = [[covariance[i][j] + (reg[i]**2 if i == j else 0) for j in range(2)] for i in range(2)]
    a, b, d = effective[0][0], effective[0][1], effective[1][1]
    determinant = a*d-b*b
    require(determinant > 0 and math.isfinite(determinant), "Covarianza singular.")
    tail = config["nominal_tail_fraction"]
    require(0 < tail < 1, "Parametro de cola invalido.")
    return dict(model_type=config["model_type"], version=1, features=config["features"], center=center,
        empirical_covariance=covariance, regularized_covariance=effective,
        inverse_covariance=[[d/determinant,-b/determinant],[-b/determinant,a/determinant]],
        regularization_std=reg, threshold_squared=-2*math.log(tail), nominal_tail_fraction=tail,
        training_samples=len(rows), unique_points=len(set(points)),
        constant_training_axes=[FIELDS[-2+i] for i in range(2) if len({p[i] for p in points}) == 1],
        labels=["habitual","atipico"], uncertainty_note=config["note"])


def predict(model, temperature, humidity):
    require(math.isfinite(temperature) and math.isfinite(humidity) and 0 <= temperature <= 50 and 0 <= humidity <= 100, "Entrada invalida.")
    t, h = temperature-model["center"][0], humidity-model["center"][1]
    inverse = model["inverse_covariance"]
    distance = max(0.0, t*t*inverse[0][0]+2*t*h*inverse[0][1]+h*h*inverse[1][1])
    score = distance/model["threshold_squared"]
    return dict(label="atipico" if score > 1 else "habitual", anomaly_score=score, mahalanobis_squared=distance)


def model_digest(model):
    payload = {k:v for k,v in model.items() if k != "model_sha256"}
    return hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()


def load_model(path):
    model = json.loads(Path(path).read_text(encoding="utf-8"))
    require(model["model_sha256"] == model_digest(model), "Modelo alterado.")
    require(model["features"] == FIELDS[-2:] and model["model_type"] == "regularized_gaussian_novelty_detector", "Modelo incompatible.")
    return model
