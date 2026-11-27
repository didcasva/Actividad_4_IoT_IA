"""Empaqueta sesiones revisadas de fondo sin mezclar escenas entre splits.

Genera PNG + info.labels para el cargador de Studio y un ZIP de respaldo.
No sube datos. La revision visual y la confirmacion del operador son obligatorias.
"""
import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session", type=Path, action="append", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    assert not args.output.exists(), "Conservar los paquetes anteriores; usar otro output"
    args.output.mkdir(parents=True)
    files, source_groups, seen_hashes = [], {}, set()
    for directory in args.session:
        manifest = json.loads((directory / "session.json").read_text(encoding="utf-8"))
        assert manifest["operator_confirmed_empty"] and manifest["visual_review"]["approved_empty"]
        assert manifest["status"] == "reviewed_empty"
        source_group = manifest.get("scene_group", manifest["session"])
        split = manifest["split"]
        assert split in ("training", "testing")
        assert source_groups.setdefault(source_group, split) == split, "Una escena no puede estar en train y test"
        for sample in manifest["samples"]:
            name = sample["name"] + ".png"
            raw = (directory / name).read_bytes()
            sha = hashlib.sha256(raw).hexdigest()
            assert sha == sample["png_sha256"], "Imagen alterada despues de la captura"
            if sha in seen_hashes:
                continue
            seen_hashes.add(sha)
            assert not (args.output / name).exists()
            (args.output / name).write_bytes(raw)
            files.append({"path": name, "name": sample["name"], "category": split,
                          "label": {"type": "label", "label": "fondo"}, "boundingBoxes": [],
                          "metadata": {"source_scene": source_group, "expected_empty": "true",
                                       "camera_sequence": str(sample["result"]["sequence"]),
                                       "source_input": "camera-96x96-grayscale"}})
    assert files, "No hay negativos revisados"
    (args.output / "info.labels").write_text(json.dumps({"version": 1, "files": files}, indent=2), encoding="utf-8")
    zip_path = args.output.with_suffix(".zip")
    assert not zip_path.exists()
    with ZipFile(zip_path, "w", ZIP_DEFLATED) as archive:
        for file in args.output.iterdir():
            archive.write(file, file.name)
    report = {"images": len(files), "source_groups": source_groups,
              "image_sha256": sorted(seen_hashes), "zip_sha256": hashlib.sha256(zip_path.read_bytes()).hexdigest(),
              "source_manifests": [str((s / "session.json").resolve()) for s in args.session],
              "uploaded": False, "trained": False}
    args.output.with_suffix(".manifest.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"images": len(files), "output": str(args.output.resolve()), "source_groups": source_groups}))


if __name__ == "__main__":
    main()
