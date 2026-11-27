"""Captura negativos reales con la entrada exacta de la CAM y conserva la referencia.

La ausencia de objetos debe confirmarla el operador antes de ejecutar cada sesion.
Una sesion completa pertenece a un unico split; sus fotogramas no son escenas
independientes entre si. No sube datos ni cambia el modelo instalado.
"""
import argparse
from datetime import datetime, timezone
import hashlib
from io import BytesIO
import json
from pathlib import Path
import time
from urllib.request import Request, build_opener, ProxyHandler
from urllib.error import HTTPError

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--session", required=True)
    parser.add_argument("--split", choices=("training", "testing"), required=True)
    parser.add_argument("--samples", type=int, default=5)
    parser.add_argument("--operator-confirmed-empty", action="store_true", required=True)
    args = parser.parse_args()
    if not 1 <= args.samples <= 20 or not args.session.replace("-", "").isalnum():
        parser.error("samples: 1-20; session: letras, numeros y guiones")
    if not args.url.startswith("http://"):
        parser.error("Se requiere la URL HTTP local de la CAM")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    out = ROOT / ".secrets/ampoule-retraining-r1/negative-sessions" / f"{args.session}-{stamp}"
    out.mkdir(parents=True)
    opener = build_opener(ProxyHandler({}))

    def fetch(route, method="GET"):
        request = Request(args.url.rstrip("/") + route, method=method,
                          data=b"" if method == "POST" else None,
                          headers={"Cache-Control": "no-store"})
        with opener.open(request, timeout=35) as response:
            data = response.read()
            if response.headers.get("Content-Length"):
                assert len(data) == int(response.headers["Content-Length"])
            return data

    manifest = {"session": args.session, "split": args.split,
                "operator_confirmed_empty": True, "independent_scene_count": 1,
                "started_utc": stamp, "status": "running", "samples": [],
                "uploaded": False, "trained": False}
    manifest_path = out / "session.json"
    manifest["initial_camera"] = json.loads(fetch("/status"))

    def capture():
        # AWS also requests an inference every 30 s. If that request replaces
        # our retained frame, discard this attempt rather than mix references.
        for attempt in range(5):
            result = json.loads(fetch("/infer", "POST"))
            seq = result["sequence"]
            try:
                jpeg = fetch(f"/inference/frame.jpg?seq={seq}")
                bmp = fetch(f"/inference/input.bmp?seq={seq}")
                return result, jpeg, bmp
            except HTTPError as error:
                if error.code != 409:
                    raise
                manifest.setdefault("expired_attempts", []).append(seq)
                print(f"Analisis {seq} sustituido por la captura automatica; repitiendo", flush=True)
        raise RuntimeError("No se pudo conservar una referencia de imagen estable")

    try:
        # Flush queued frames after the operator changes the physical scene.
        manifest["warmup_jpeg_sha256"] = []
        for _ in range(2):
            raw = fetch("/capture")
            Image.open(BytesIO(raw)).verify()
            manifest["warmup_jpeg_sha256"].append(hashlib.sha256(raw).hexdigest())
        for i in range(args.samples):
            result, jpeg, bmp = capture()
            assert result["valid"] and result["error"] == 0
            assert result["heap_intact"] and result["preprocess_buffers_intact"]
            assert result["camera_boot_id"] == manifest["initial_camera"]["boot_id"]
            seq = result["sequence"]
            image = Image.open(BytesIO(jpeg)); image.load()
            assert image.size == (1600, 1200)
            model_input = Image.open(BytesIO(bmp)); model_input.load()
            assert model_input.size == (96, 96)
            assert all(r == g == b for r, g, b in model_input.convert("RGB").get_flattened_data())
            name = f"fondo-{args.session}-{i+1:02d}-seq{seq}"
            (out / f"{name}.jpg").write_bytes(jpeg)
            (out / f"{name}.bmp").write_bytes(bmp)
            model_input.convert("L").save(out / f"{name}.png")
            sample = {"name": name, "result": result,
                      "jpeg_sha256": hashlib.sha256(jpeg).hexdigest(),
                      "input_bmp_sha256": hashlib.sha256(bmp).hexdigest(),
                      "png_sha256": hashlib.sha256((out/f"{name}.png").read_bytes()).hexdigest(),
                      "bounding_boxes": [], "expected_empty": True,
                      "baseline_false_positive": result["count"] > 0}
            manifest["samples"].append(sample)
            manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            print(f"{name}: v{result['model_version']} {result['count']} detecciones; negativo confirmado por operador", flush=True)
            time.sleep(.2)
        manifest["final_camera"] = json.loads(fetch("/status"))
        assert manifest["final_camera"]["boot_id"] == manifest["initial_camera"]["boot_id"]
        assert manifest["final_camera"]["frames_failed"] == manifest["initial_camera"]["frames_failed"]
        manifest["status"] = "captured_pending_visual_review"
        manifest["baseline_false_positive_frames"] = sum(s["baseline_false_positive"] for s in manifest["samples"])
        sheet = Image.new("RGB", (480, 220 * len(manifest["samples"])), "white")
        draw = ImageDraw.Draw(sheet)
        for i, sample in enumerate(manifest["samples"]):
            image = Image.open(out / (sample["name"] + ".jpg"))
            image.thumbnail((280, 190))
            sheet.paste(image, (0, i * 220 + 22))
            model_input = Image.open(out / (sample["name"] + ".png")).resize((192, 192))
            sheet.paste(model_input, (285, i * 220 + 22))
            draw.text((4, i * 220 + 3), sample["name"] + f" | detecciones v{sample['result']['model_version']}: {sample['result']['count']}", fill="black")
        sheet.save(out / "review.jpg")
    except Exception as error:
        manifest["status"] = "failed"
        manifest["error"] = str(error)
        raise
    finally:
        manifest["finished_utc"] = datetime.now(timezone.utc).isoformat()
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print(f"Registro: {manifest_path}", flush=True)


if __name__ == "__main__":
    main()
