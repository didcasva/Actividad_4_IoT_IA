"""Prueba ESP-NOW real: RTT, ordenes de captura y convivencia con HTTP."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import statistics
import time
from urllib.request import urlopen
from urllib.parse import urlsplit
from sensor_serial import open_sensor_port
from verify_camera_wifi import jpeg_size

ROOT = Path(__file__).resolve().parents[1]


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def command(port, text):
    port.write((text + "\n").encode("ascii"))
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        raw = port.readline()
        if raw.startswith(b"{") and raw.endswith(b"\n"):
            return json.loads(raw)
    raise RuntimeError(f"Sin respuesta USB al comando {text}.")


def get_json(base, route):
    with urlopen(base + route, timeout=15) as response:
        return json.load(response)


def wait_link(port, predicate):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        value = command(port, "LINK STATUS")
        if predicate(value):
            return value
        time.sleep(0.025)
    raise RuntimeError("Tiempo agotado esperando confirmacion ESP-NOW de la aplicacion.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True)
    parser.add_argument("--url", required=True)
    parser.add_argument("--camera-firmware", default="ruta-salud-camera-wifi-v8-uxga-espnow",
                        choices=["ruta-salud-camera-wifi-v3-espnow", "ruta-salud-camera-wifi-v4-espnow", "ruta-salud-camera-wifi-v5-uxga-espnow", "ruta-salud-camera-wifi-v6-uxga-espnow", "ruta-salud-camera-wifi-v7-uxga-espnow", "ruta-salud-camera-wifi-v8-uxga-espnow", "ruta-salud-camera-wifi-v9-uxga-fomo-v5-espnow", "ruta-salud-camera-wifi-v10-uxga-fomo-v5-espnow", "ruta-salud-camera-wifi-v11-uxga-fomo-v5-espnow"])
    parser.add_argument("--sensor-firmware", default="ruta-salud-sensors-v2-espnow", choices=["ruta-salud-sensors-v2-espnow", "ruta-salud-sensors-v3-espnow-fomo", "ruta-salud-sensors-v4-motion-espnow", "ruta-salud-sensors-v5-environment-motion-espnow", "ruta-salud-sensors-v6-aws-edge-espnow", "ruta-salud-sensors-v7-aws-edge-espnow", "ruta-salud-sensors-v8-mcp-alarms-espnow"])
    parser.add_argument("--pings", type=int, default=30)
    parser.add_argument("--captures", type=int, default=3)
    args = parser.parse_args()
    parsed = urlsplit(args.url)
    if parsed.scheme != "http" or not parsed.netloc or parsed.username or parsed.password or parsed.path not in {"", "/"}:
        parser.error("Usar la URL HTTP local de la CAM, sin rutas ni credenciales.")
    if not 5 <= args.pings <= 50 or not 1 <= args.captures <= 5:
        parser.error("pings: 5-50; captures: 1-5.")
    base = args.url.rstrip("/")
    expected_size = (1600, 1200) if "uxga" in args.camera_firmware else (320, 240)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    output = ROOT / ".secrets" / "espnow-tests"
    output.mkdir(parents=True, exist_ok=True)
    manifest = output / f"espnow-{stamp}.json"
    record = {"started_at_utc": datetime.now(timezone.utc).isoformat(), "status": "running",
              "port": args.port, "camera_url": base, "pings": [], "captures": [], "http_frames": [],
              "measurement": "RTT S3->CAM->S3, reloj monotono de la S3; no mide latencia unidireccional ni inferencia"}
    session_start = time.monotonic()

    def http_capture_load():
        for index in range(args.captures):
            http_start = time.monotonic()-session_start
            with urlopen(base + f"/capture?t={time.time_ns()}", timeout=65) as response:
                data = response.read()
                require(int(response.headers.get("Content-Length", -1)) == len(data), "JPEG HTTP incompleto.")
                number = int(response.headers.get("X-Capture-Number", -1))
            require(jpeg_size(data) == expected_size, "JPEG HTTP con dimensiones incorrectas.")
            path = output / f"http-{stamp}-{index+1}.jpg"
            path.write_bytes(data)
            record["http_frames"].append({"path": str(path.resolve()), "bytes": len(data),
                "frame_id": number, "sha256": hashlib.sha256(data).hexdigest(),
                "host_start_s": http_start, "host_end_s": time.monotonic()-session_start})

    try:
        camera = get_json(base, "/status")
        record["initial_camera"] = camera
        require(camera["firmware"] == args.camera_firmware, "Firmware de CAM distinto del esperado.")
        require(camera["wifi_connected"] and camera["camera_ready"], "CAM sin Wi-Fi o sensor.")
        with open_sensor_port(args.port) as port:
            command(port, "STREAM OFF")
            sensor = command(port, "STATUS")
            record["initial_sensor"] = sensor
            require(sensor["firmware"] == args.sensor_firmware, "La S3 aun no ejecuta ESP-NOW v2.")
            require(sensor["wifi_connected"], "S3 sin conexion Wi-Fi para la prueba de convivencia.")
            for link in (camera["espnow"], sensor["espnow"]):
                require(link["ready"] and link["encrypted"] and link["packet_bytes"] == 48, "Enlace no inicializado/cifrado.")
            require(sensor["espnow"]["channel"] == camera["espnow"]["channel"], "Las placas usan canales distintos.")
            require(sensor["espnow"]["peer"] == camera["espnow"]["mac"] and
                    camera["espnow"]["peer"] == sensor["espnow"]["mac"], "Las MAC configuradas no coinciden.")
            with ThreadPoolExecutor(max_workers=1) as pool:
                load = pool.submit(http_capture_load)
                for index in range(args.pings):
                    ping_start = time.monotonic()-session_start
                    queued = command(port, "LINK PING")
                    require(queued.get("event") == "link_queued" and queued["seq"] > 0, "No se acepto PING.")
                    link = wait_link(port, lambda s: s["last_ping_seq"] == queued["seq"])
                    record["pings"].append({"seq": queued["seq"], "rtt_us": link["last_ping_rtt_us"],
                        "retries": link["last_ping_retries"], "host_start_s": ping_start,
                        "host_end_s": time.monotonic()-session_start})
                    if (index+1) % 10 == 0:
                        print(f"ESP-NOW: {index+1}/{args.pings} PONG confirmados.", flush=True)
                load.result()
            previous_frame = 0
            for index in range(args.captures):
                queued = command(port, "LINK CAPTURE")
                require(queued.get("event") == "link_queued" and queued["seq"] > 0, "No se acepto CAPTURE.")
                link = wait_link(port, lambda s: s["capture"]["reply_seq"] == queued["seq"] and
                                                 s["capture"]["reply_boot"] == queued["boot_id"])
                capture = link["capture"]
                require(capture["status"] == 0 and capture["jpeg_bytes"] >= 4 and
                        (capture["width"], capture["height"]) == expected_size, "La captura ordenada fallo.")
                require(capture["frame_id"] > previous_frame, "Se repitio una captura anterior.")
                previous_frame = capture["frame_id"]
                record["captures"].append(capture)
                print(f"Orden ESP-NOW {index+1}: captura real #{previous_frame}, {capture['jpeg_bytes']} bytes.", flush=True)
            # Esperar el ACK de la ultima respuesta recibida por la CAM.
            wait_link(port, lambda s: s["last_ack_seq"] == queued["seq"] and s["last_ack_type"] == 3)
            time.sleep(0.1)
            final_sensor = command(port, "STATUS")
        final_camera = get_json(base, "/status")
        record["final_sensor"] = final_sensor
        record["final_camera"] = final_camera
        for first, last in ((camera, final_camera), (sensor, final_sensor)):
            require(first["boot_id"] == last["boot_id"], "Una placa se reinicio.")
            for field in ("timeouts", "rx_drops", "tx_drops", "invalid", "api_errors"):
                require(first["espnow"][field] == last["espnow"][field], f"ESP-NOW aumento {field}.")
        require(final_camera["espnow"]["acked"]-camera["espnow"]["acked"] == args.captures,
                "Faltan ACK de las respuestas de captura.")
        require(final_camera["frames_failed"] == camera["frames_failed"], "Hubo un fallo de captura.")
        require(final_sensor["imu"]["read_errors"] == sensor["imu"]["read_errors"], "Hubo un fallo I2C.")
        require(final_sensor["dht"]["errors"] == sensor["dht"]["errors"], "Hubo un fallo DHT.")
        if "fomo-v5" in args.camera_firmware:
            require(final_camera["model_ready"] and final_camera["model"]["deployment_version"] == 5,
                    "Modelo v5 no listo durante la prueba de convivencia.")
            require(final_camera["model"]["successful_inferences"] == camera["model"]["successful_inferences"],
                    "La prueba de radio no debe generar inferencias por su cuenta.")
        else:
            require(final_sensor["espnow"]["detection"]["seq"] == 0 and not final_camera["model_ready"],
                    "Esta prueba de enlace no debe publicar detecciones simuladas.")
        rtt = sorted(value["rtt_us"] for value in record["pings"])
        overlaps = sum(any(ping["host_start_s"] < frame["host_end_s"] and
                           ping["host_end_s"] > frame["host_start_s"]
                           for frame in record["http_frames"]) for ping in record["pings"])
        require(overlaps > 0, "No hubo solapamiento temporal entre PING y HTTP; repetir prueba de convivencia.")
        record["metrics"] = {"pings_completed": len(rtt), "missing_pongs": args.pings-len(rtt),
            "rtt_ms_min": min(rtt)/1000, "rtt_ms_mean": statistics.mean(rtt)/1000,
            "rtt_ms_p95": rtt[math.ceil(len(rtt)*.95)-1]/1000, "rtt_ms_max": max(rtt)/1000,
            "ping_retries": sum(value["retries"] for value in record["pings"]),
            "captures_confirmed": len(record["captures"]), "http_captures": len(record["http_frames"]),
            "pings_overlapping_http": overlaps}
        record["status"] = "passed"
        print(json.dumps(record["metrics"], indent=2), flush=True)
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
