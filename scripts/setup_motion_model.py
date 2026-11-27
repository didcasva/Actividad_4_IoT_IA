"""Adapta un export C++ verificado de movimiento a Arduino ESP32, conservando pesos."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
LIBRARY = ROOT / "firmware/libraries/RutaSaludMotion"
SOURCES = {".c", ".cc", ".cpp", ".s", ".S"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args()
    archive_hash = hashlib.sha256(args.archive.read_bytes()).hexdigest()
    require(archive_hash == args.sha256.lower(), "El ZIP no coincide con el hash revisado.")
    copied, omitted, patched = [], [], []
    with ZipFile(args.archive) as archive:
        metadata = archive.read("model-parameters/model_metadata.h").decode("utf-8")
        def macro(name):
            match = re.search(r"^#define\s+"+re.escape(name)+r"\s+([^\r\n]+)", metadata, re.M)
            require(match, f"Falta {name} en los metadatos del modelo.")
            return match[1].strip()
        require(int(macro("EI_CLASSIFIER_PROJECT_ID")) == 1175229, "Proyecto distinto del movimiento aprobado.")
        require(float(macro("EI_CLASSIFIER_FREQUENCY")) == 100, "Frecuencia distinta de la captura real.")
        require(int(macro("EI_CLASSIFIER_RAW_SAMPLES_PER_FRAME")) == 6, "El modelo debe recibir seis ejes.")
        require(int(macro("EI_CLASSIFIER_RAW_SAMPLE_COUNT")) == 200, "El modelo debe usar ventanas de 2 s.")
        frame = macro("EI_CLASSIFIER_DSP_INPUT_FRAME_SIZE")
        require(frame in {"1200", "(EI_CLASSIFIER_RAW_SAMPLE_COUNT * EI_CLASSIFIER_RAW_SAMPLES_PER_FRAME)"}, "Revisar longitud de entrada.")
        require(macro("EI_CLASSIFIER_FUSION_AXES_STRING") == '"accX + accY + accZ + gyrX + gyrY + gyrZ"', "Orden de ejes inesperado.")
        require(float(macro("EI_CLASSIFIER_THRESHOLD")) == 0.6, "Revisar umbral contra la prueba reservada.")
        require(int(macro("EI_CLASSIFIER_LABEL_COUNT")) == 3, "Numero de clases inesperado.")
        require(int(macro("EI_CLASSIFIER_QUANTIZATION_ENABLED")) == 1, "Seleccionar el export INT8 revisado.")
        version = int(macro("EI_CLASSIFIER_PROJECT_DEPLOY_VERSION"))
        record_path = ROOT/".secrets/motion-model-import.json"
        if record_path.exists():
            previous = json.loads(record_path.read_text(encoding="utf-8"))
            require(previous["sha256"] == archive_hash, "La biblioteca existente corresponde a otro export; conservarla antes de cambiar version.")
        elif LIBRARY.exists():
            require(not any(LIBRARY.rglob("*")), "Biblioteca existente sin inventario; revisar antes de mezclar archivos.")
        for info in archive.infolist():
            if info.is_dir():
                continue
            relative = PurePosixPath(info.filename)
            require(not relative.is_absolute() and ".." not in relative.parts, "Ruta insegura en ZIP.")
            if info.filename == "README.txt":
                LIBRARY.mkdir(parents=True, exist_ok=True)
                (LIBRARY/"EXPORT-README.txt").write_bytes(archive.read(info))
                continue
            if not relative.parts or relative.parts[0] not in {"edge-impulse-sdk", "model-parameters", "tflite-model"}:
                continue
            require(info.file_size < 50_000_000, "Archivo inesperadamente grande.")
            if relative.suffix in SOURCES:
                supported = info.filename.startswith(("tflite-model/", "edge-impulse-sdk/dsp/", "edge-impulse-sdk/tensorflow/", "edge-impulse-sdk/porting/arduino/"))
                if not supported or any(part in {"cmsis_nn", "esp_nn"} for part in relative.parts):
                    omitted.append(info.filename)
                    continue
            data = archive.read(info)
            if info.filename == "edge-impulse-sdk/classifier/ei_classifier_config.h":
                marker = b"#define _EI_CLASSIFIER_CONFIG_H_"
                require(marker in data, "Revisar guard de configuracion del SDK.")
                data = data.replace(marker, marker+b"\n#define EI_CLASSIFIER_TFLITE_ENABLE_ESP_NN 0\n#define EI_CLASSIFIER_TFLITE_ENABLE_CMSIS_NN 0", 1)
                patched.append(info.filename)
            if info.filename == "edge-impulse-sdk/porting/ei_classifier_porting.h":
                marker = b"#ifndef EI_PORTING_ESPRESSIF"
                require(marker in data, "Revisar seleccion del port Arduino.")
                data = data.replace(marker, b"#define EI_PORTING_ESPRESSIF 0\n"+marker, 1)
                patched.append(info.filename)
            if info.filename == "edge-impulse-sdk/porting/arduino/ei_classifier_porting.cpp":
                # Continuous inference can run across the 32-bit micros() wrap.
                # ESP32's timer keeps SDK durations monotonic on this target.
                marker = b"#include <Arduino.h>"
                require(marker in data and b"return micros();" in data, "Revisar los temporizadores del port Arduino.")
                data = data.replace(marker, marker+b"\n#include <esp_timer.h>", 1)
                data = data.replace(b"return micros();", b"return uint64_t(esp_timer_get_time());", 1)
                patched.append(info.filename)
            destination = LIBRARY/"src"/Path(*relative.parts)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
            copied.append({"path": str(destination.relative_to(ROOT)), "sha256": hashlib.sha256(data).hexdigest()})
    (LIBRARY/"library.properties").write_text(
        f"name=RutaSaludMotion\nversion={version}.0.0\nauthor=Edge Impulse / Ruta Salud\n"
        "maintainer=Ruta Salud\nsentence=Movimiento MPU6050: reposo, movimiento suave y agitacion.\n"
        "paragraph=Modelo entrenado con capturas reales a 100 Hz y seis ejes.\n"
        "category=Data Processing\narchitectures=esp32\nincludes=RutaSaludMotion.h\n", encoding="utf-8")
    (LIBRARY/"src/RutaSaludMotion.h").write_text('#pragma once\n#include "edge-impulse-sdk/classifier/ei_run_classifier.h"\n', encoding="utf-8")
    record = dict(archive=str(args.archive.resolve()),sha256=archive_hash,project_id=1175229,
                  deployment_version=version,copied=copied,omitted_sources=omitted,
                  patched_configuration_headers=patched,kernels="reference",weights_modified=False)
    record_path.write_text(json.dumps(record,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"project_id":1175229,"deployment_version":version,"files":len(copied),"sha256":archive_hash,"weights_modified":False}))


if __name__ == "__main__":
    main()
