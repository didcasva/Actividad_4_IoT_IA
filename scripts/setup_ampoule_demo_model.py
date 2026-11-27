"""Prepara el export verificado R3 float32 sin entrenar ni cargar las placas."""
import argparse
import hashlib
import os
from pathlib import Path, PurePosixPath
import re
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_SHA256 = "d47c9b9ce681fd1f9b5043baa6516ecf2be8c5b57ea0a3ba453f3088e5c9b789"
LIBRARY = ROOT / "firmware/libraries/RutaSaludAmpouleDemoR3"
SOURCES = {".c", ".cc", ".cpp", ".s", ".S"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def prepare(archive_path, output):
    require(hashlib.sha256(archive_path.read_bytes()).hexdigest() == EXPECTED_SHA256,
            "El ZIP no coincide con el export R3 float32 revisado.")
    files = {}
    with ZipFile(archive_path) as archive:
        meta = archive.read("model-parameters/model_metadata.h").decode("utf-8")
        variables = archive.read("model-parameters/model_variables.h").decode("utf-8")
        for macro, expected in {"EI_CLASSIFIER_PROJECT_ID": "1174166",
                                "EI_CLASSIFIER_PROJECT_DEPLOY_VERSION": "2",
                                "EI_CLASSIFIER_QUANTIZATION_ENABLED": "0",
                                "EI_CLASSIFIER_INPUT_WIDTH": "96",
                                "EI_CLASSIFIER_INPUT_HEIGHT": "96",
                                "EI_CLASSIFIER_OBJECT_DETECTION_THRESHOLD": "0.2"}.items():
            match = re.search(r"^#define\s+" + macro + r"\s+([^\r\n]+)", meta, re.M)
            require(match and match[1].strip() == expected, f"Metadato inesperado: {macro}")
        require(".impulse_id = 5," in variables and '"Ampolla", "Ampolla_rota"' in variables,
                "Impulso o etiquetas diferentes del export revisado.")
        for entry in archive.infolist():
            if entry.is_dir():
                continue
            relative = PurePosixPath(entry.filename)
            require(not relative.is_absolute() and ".." not in relative.parts
                    and "\\" not in entry.filename and ":" not in entry.filename, "Ruta insegura en ZIP.")
            if relative.parts[0] not in {"edge-impulse-sdk", "model-parameters", "tflite-model"}:
                continue
            if relative.suffix in SOURCES:
                supported = entry.filename.startswith(("tflite-model/", "edge-impulse-sdk/dsp/",
                    "edge-impulse-sdk/tensorflow/", "edge-impulse-sdk/porting/arduino/"))
                if not supported or any(part in {"cmsis_nn", "esp_nn"} for part in relative.parts):
                    continue
            data = archive.read(entry)
            if entry.filename == "edge-impulse-sdk/classifier/ei_classifier_config.h":
                marker = b"#define _EI_CLASSIFIER_CONFIG_H_"
                require(marker in data, "Revisar configuracion del SDK.")
                data = data.replace(marker, marker + b"\n#define EI_CLASSIFIER_TFLITE_ENABLE_ESP_NN 0\n#define EI_CLASSIFIER_TFLITE_ENABLE_CMSIS_NN 0\n#define SILENCE_EI_CLASSFIER_OBJECT_DETECTION_COUNT_WARNING 1", 1)
            if entry.filename == "edge-impulse-sdk/porting/ei_classifier_porting.h":
                marker = b"#ifndef EI_PORTING_ESPRESSIF"
                require(marker in data, "Revisar port Arduino del SDK.")
                data = data.replace(marker, b"#define EI_PORTING_ESPRESSIF 0\n" + marker, 1)
            files["src/" + entry.filename] = data
    properties = (
        "name=RutaSaludAmpouleDemoR3\nversion=6.0.0\nauthor=Edge Impulse / Ruta Salud\n"
        "maintainer=Ruta Salud\nsentence=FOMO de demostracion R3 float32.\n"
        "paragraph=Proyecto 1174166, impulse 5, deployment 2, umbral 0.2.\n"
        "category=Data Processing\narchitectures=esp32\nincludes=RutaSaludAmpouleDemoR3.h\n")
    header = '#pragma once\n#include "edge-impulse-sdk/classifier/ei_run_classifier.h"\n'
    # Match the text files produced by the original Windows preparation.
    files["library.properties"] = properties.replace("\n", os.linesep).encode("utf-8")
    files["src/RutaSaludAmpouleDemoR3.h"] = header.replace("\n", os.linesep).encode("utf-8")
    existing = {p.relative_to(output).as_posix(): p for p in output.rglob("*") if p.is_file()} if output.exists() else {}
    if existing:
        require(existing.keys() == files.keys() and all(existing[k].read_bytes() == v for k, v in files.items()),
                "La biblioteca existente difiere; conservarla y elegir otro --output antes de continuar.")
        return len(files), "already_matches"
    for relative, data in files.items():
        destination = output / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
    return len(files), "prepared"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=LIBRARY)
    args = parser.parse_args()
    count, status = prepare(args.archive, args.output)
    print(f"R3 float32: {status}; {count} archivos, SHA-256 verificado, pesos conservados.")


if __name__ == "__main__":
    main()
