"""Adapta el export C++ v5 aportado por el usuario a una biblioteca Arduino local."""
from pathlib import Path, PurePosixPath
from zipfile import ZipFile
import hashlib
import json

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "captura_imagen_ampolletas-cpp-mcu-v5-impulse-#1.zip"
EXPECTED_SHA256 = "7a6abbefc0c36771c1ede9e8207db52142164e445046d7f15bed0c0e8299bc5b"
LIBRARY = ROOT / "firmware/libraries/RutaSaludAmpouleV5"
SOURCE_EXTENSIONS = {".c", ".cc", ".cpp", ".s", ".S"}


def main():
    assert hashlib.sha256(ARCHIVE.read_bytes()).hexdigest() == EXPECTED_SHA256
    LIBRARY.mkdir(parents=True, exist_ok=True)
    copied, omitted, patched = [], [], []
    with ZipFile(ARCHIVE) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            relative = PurePosixPath(info.filename)
            assert not relative.is_absolute() and ".." not in relative.parts
            if relative.parts[0] not in {"edge-impulse-sdk", "model-parameters", "tflite-model"}:
                continue
            if relative.suffix in SOURCE_EXTENSIONS:
                supported = info.filename.startswith(("tflite-model/", "edge-impulse-sdk/dsp/", "edge-impulse-sdk/tensorflow/", "edge-impulse-sdk/porting/arduino/"))
                if not supported or any(part in {"cmsis_nn", "esp_nn"} for part in relative.parts):
                    omitted.append(info.filename)
                    continue
            data = archive.read(info)
            # Reference kernels avoid SDK assembly tied to another ESP-IDF release.
            if info.filename == "edge-impulse-sdk/classifier/ei_classifier_config.h":
                marker = b"#define _EI_CLASSIFIER_CONFIG_H_"
                data = data.replace(marker, marker + b"\n#define EI_CLASSIFIER_TFLITE_ENABLE_ESP_NN 0\n#define EI_CLASSIFIER_TFLITE_ENABLE_CMSIS_NN 0\n#define SILENCE_EI_CLASSFIER_OBJECT_DETECTION_COUNT_WARNING 1", 1)
                patched.append(info.filename)
            if info.filename == "edge-impulse-sdk/porting/ei_classifier_porting.h":
                # The Arduino port provides time/serial; our adapter overrides its weak allocators.
                marker = b"#ifndef EI_PORTING_ESPRESSIF"
                data = data.replace(marker, b"#define EI_PORTING_ESPRESSIF 0\n" + marker, 1)
                patched.append(info.filename)
            destination = LIBRARY / "src" / Path(*relative.parts)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
            copied.append(info.filename)
    (LIBRARY / "library.properties").write_text(
        "name=RutaSaludAmpouleV5\nversion=5.0.0\nauthor=Edge Impulse / Ruta Salud\n"
        "maintainer=Ruta Salud\nsentence=FOMO Ampolla y Ampolla_rota, export v5 INT8.\n"
        "paragraph=Adaptador Arduino ESP32 del ZIP C++ proporcionado por el usuario.\n"
        "category=Data Processing\narchitectures=esp32\nincludes=RutaSaludAmpouleV5.h\n", encoding="utf-8")
    (LIBRARY / "src/RutaSaludAmpouleV5.h").write_text(
        '#pragma once\n#include "edge-impulse-sdk/classifier/ei_run_classifier.h"\n', encoding="utf-8")
    record = {"archive": ARCHIVE.name, "sha256": EXPECTED_SHA256,
              "copied_count": len(copied), "copied": copied, "omitted_source_files": omitted,
              "patched_configuration_headers": patched, "kernels": "reference", "weights_modified": False}
    (ROOT / ".secrets/ampoule-v5-import.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(f"Modelo v5: {len(copied)} archivos adaptados, pesos conservados, kernels de referencia.")


if __name__ == "__main__":
    main()
