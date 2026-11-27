"""Verifica inferencia real, JPEG asociado, entrada gris y resultado recibido por la S3."""
import argparse
from contextlib import nullcontext
from datetime import datetime, timezone
import hashlib
from io import BytesIO
import json
import math
from pathlib import Path
import time
from urllib.request import Request, build_opener, ProxyHandler
from urllib.error import HTTPError

from PIL import Image
from sensor_serial import open_sensor_port
from verify_espnow import command, wait_link

ROOT = Path(__file__).resolve().parents[1]
SENSOR_FIRMWARE = "ruta-salud-sensors-v10-mcp-alarms-ampoule-r3-f32-espnow"
MODEL_PROFILES = {
    "demo-r3": {"firmware": "ruta-salud-camera-wifi-v12-uxga-fomo-r3-f32-espnow",
                "model_version": 6, "deployment_version": 2, "quantized": False,
                "threshold": 0.2, "project_id": 1174166, "impulse_id": 5},
    "v5": {"firmware": "ruta-salud-camera-wifi-v11-uxga-fomo-v5-espnow",
           "model_version": 5, "deployment_version": 5, "quantized": True, "threshold": 0.5},
}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    receiver = parser.add_mutually_exclusive_group(required=True)
    receiver.add_argument("--port")
    receiver.add_argument("--camera-only", action="store_true", help="Comprueba la CAM mientras la S3 sigue como puente; no valida ESP-NOW.")
    parser.add_argument("--expected", choices=["diagnostico", "Ampolla", "Ampolla_rota", "vacio"], default="diagnostico")
    parser.add_argument("--samples", type=int, default=3)
    parser.add_argument("--model-profile", choices=MODEL_PROFILES, default="demo-r3")
    parser.add_argument("--sensor-firmware", default=SENSOR_FIRMWARE,
                        choices=[SENSOR_FIRMWARE, "ruta-salud-sensors-v3-espnow-fomo", "ruta-salud-sensors-v4-motion-espnow", "ruta-salud-sensors-v5-environment-motion-espnow", "ruta-salud-sensors-v6-aws-edge-espnow", "ruta-salud-sensors-v7-aws-edge-espnow", "ruta-salud-sensors-v8-mcp-alarms-espnow"])
    args = parser.parse_args()
    profile = MODEL_PROFILES[args.model_profile]
    if not 1 <= args.samples <= 5:
        parser.error("samples: 1-5")
    base = args.url.rstrip("/")
    require(base.startswith("http://"), "Usar URL HTTP local de la CAM.")
    opener = build_opener(ProxyHandler({}))

    def fetch(route, method="GET"):
        request = Request(base+route, method=method, data=b"" if method == "POST" else None,
                          headers={"Cache-Control": "no-store"})
        with opener.open(request, timeout=65) as response:
            data = response.read()
            headers = {k.lower(): v for k, v in response.headers.items()}
            if "content-length" in headers:
                require(int(headers["content-length"]) == len(data), "Respuesta HTTP incompleta.")
            return data, headers

    def state():
        return json.loads(fetch("/status")[0])

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    output = ROOT / ".secrets/inference-tests" / stamp
    output.mkdir(parents=True)
    manifest = output / "inference-test.json"
    record = {"started_at_utc": stamp, "status": "running", "expected_by_operator": args.expected,
              "url": base, "model_profile": profile, "observations": [], "accuracy_claim": False}

    def capture_reference():
        for _ in range(5):
            result = json.loads(fetch("/infer", "POST")[0])
            require(result["valid"] and result["error"] == 0, "Fallo de inferencia real.")
            seq = result["sequence"]
            try:
                jpeg, headers = fetch(f"/inference/frame.jpg?seq={seq}")
                bmp, _ = fetch(f"/inference/input.bmp?seq={seq}")
                return result, jpeg, headers, bmp
            except HTTPError as error:
                if error.code != 409:
                    raise
                record.setdefault("expired_frame_attempts", []).append(seq)
        raise RuntimeError("Las capturas automaticas sustituyeron todas las referencias; repetir el ensayo.")

    try:
        camera = state()
        record["initial_camera"] = camera
        require(camera["firmware"] == profile["firmware"] and camera["model_ready"] and camera["camera_ready"], "CAM/modelo no listos o version inesperada.")
        model = camera["model"]
        require(model["deployment_version"] == profile["deployment_version"] and model["self_test_passed"], "Export o inicializacion distintos del perfil.")
        require(model["quantized"] == profile["quantized"] and abs(model["threshold"]-profile["threshold"]) < 1e-6, "Precision o umbral distintos del perfil.")
        for key in ("project_id", "impulse_id"):
            if key in profile:
                require(model[key] == profile[key], "Procedencia del modelo distinta del perfil.")
        with (nullcontext(None) if args.camera_only else open_sensor_port(args.port)) as port:
            sensor = None
            if port is not None:
                command(port, "STREAM OFF")
                sensor = command(port, "STATUS")
                record["initial_sensor"] = sensor
                require(sensor["firmware"] == args.sensor_firmware, "Firmware de sensores distinto del esperado.")
            for index in range(args.samples):
                result, jpeg, headers, bmp = capture_reference()
                require(result["valid"] and result["error"] == 0 and result["model_version"] == profile["model_version"], "Fallo de inferencia real o version distinta.")
                require(result["preprocess_buffers_intact"], "Se alteraron los limites de los buffers de preprocesamiento.")
                require(result["heap_intact"], "La memoria no paso la comprobacion de integridad despues de inferir.")
                require(result["camera_boot_id"] == camera["boot_id"], "CAM reiniciada.")
                require(result["sequence"] > 0 and result["frame_id"] > 0 and result["inference_us"] > 0, "Resultado sin referencia real.")
                require(result["count"] == len(result["detections"]), "Cantidad de objetos inconsistente.")
                for box in result["detections"]:
                    require(box["label"] in {"Ampolla", "Ampolla_rota"}, "Etiqueta inesperada.")
                    require(math.isfinite(box["confidence"]) and profile["threshold"] <= box["confidence"] <= 1, "Confianza invalida.")
                    require(0 <= box["x"] < 96 and 0 <= box["y"] < 96 and box["width"] > 0 and box["height"] > 0, "Coordenadas invalidas.")
                seq = result["sequence"]
                require(int(headers.get("x-inference-sequence", -1)) == seq, "JPEG de otro analisis.")
                with Image.open(BytesIO(jpeg)) as im:
                    im.verify()
                with Image.open(BytesIO(jpeg)) as im:
                    im.load()
                    require(im.size == (1600, 1200), "JPEG original con dimensiones incorrectas.")
                with Image.open(BytesIO(bmp)) as im:
                    im.load()
                    require(im.size == (96, 96), "Entrada de modelo con dimensiones incorrectas.")
                    rgb = im.convert("RGB")
                    require(all(r == g == b for r, g, b in rgb.getdata()), "Vista de entrada no es gris.")
                jpeg_path, input_path = output/f"frame-{seq}.jpg", output/f"input-{seq}.bmp"
                jpeg_path.write_bytes(jpeg)
                input_path.write_bytes(bmp)
                (output/f"result-{seq}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
                expected_status = 0 if result["count"] else 1
                strongest = max(result["detections"], key=lambda b: b["confidence"]) if result["count"] else None
                expected_label = {"Ampolla": 1, "Ampolla_rota": 2}[strongest["label"]] if strongest else 0
                detection = None
                if port is not None:
                    link = wait_link(port, lambda s: s["detection"]["seq"] == result["espnow_sequence"] and
                                     s["detection"]["frame_id"] == result["frame_id"])
                    detection = link["detection"]
                    require(detection["status"] == expected_status and detection["label"] == expected_label, "S3 recibio un resultado distinto del modelo.")
                    require((detection["width"], detection["height"]) == (96, 96), "S3 recibio dimensiones incorrectas.")
                    expected_confidence = round(strongest["confidence"] * 1000) if strongest else 0
                    require(abs(detection["confidence_permille"] - expected_confidence) <= 1,
                            "La confianza recibida en S3 no corresponde a la inferencia.")
                    require(detection["inference_us"] == result["inference_us"], "Tiempo de inferencia distinto en la S3.")
                classes = {box["label"] for box in result["detections"]}
                expected_match = args.expected == "diagnostico" or (not classes if args.expected == "vacio" else classes == {args.expected})
                record["observations"].append({"result": result, "received_by_s3": detection,
                    "jpeg": str(jpeg_path.resolve()), "jpeg_sha256": hashlib.sha256(jpeg).hexdigest(),
                    "input": str(input_path.resolve()), "input_sha256": hashlib.sha256(bmp).hexdigest(),
                    "full_decode_verified": True, "matches_operator_expectation": expected_match})
                manifest.write_text(json.dumps(record, indent=2), encoding="utf-8")
                receiver_state = "S3 confirmada" if detection is not None else "solo CAM, S3 sin comprobar"
                print(f"Analisis {seq}: {result['count']} objetos, {result['inference_us']/1000:.1f} ms; {receiver_state}; esperado={expected_match}", flush=True)
                time.sleep(.15)
            if port is not None:
                record["final_sensor"] = command(port, "STATUS")
        last = state()
        record["final_camera"] = last
        require(last["boot_id"] == camera["boot_id"], "CAM reiniciada durante el ensayo.")
        require(last["frames_failed"] == camera["frames_failed"], "Fallo de captura durante el ensayo.")
        if sensor is not None:
            require(record["final_sensor"]["boot_id"] == sensor["boot_id"], "S3 reiniciada.")
            for field in ("read_errors", "init_errors"):
                require(record["final_sensor"]["imu"][field] == sensor["imu"][field], "Errores nuevos de MPU.")
            require(record["final_sensor"]["dht"]["errors"] == sensor["dht"]["errors"], "Errores nuevos de DHT.")
        record["espnow_verified"] = sensor is not None
        record["workflow_verified"] = True
        record["all_expected_matches"] = all(r["matches_operator_expectation"] for r in record["observations"])
        record["status"] = "passed" if record["all_expected_matches"] else "failed_expected_detection"
        require(record["all_expected_matches"], "El modelo no coincide con la escena indicada; ver resultados conservados.")
    except Exception as error:
        if record["status"] == "running":
            record["status"] = "failed"
        record["error"] = str(error)
        raise
    finally:
        record["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        manifest.write_text(json.dumps(record, indent=2), encoding="utf-8")
        print(f"Registro: {manifest}", flush=True)


if __name__ == "__main__":
    main()
