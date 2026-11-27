"""Prepara claves locales de ESP-NOW y copia el Wi-Fi existente a la S3."""
import json
import os
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
KEYS = ROOT / ".secrets" / "espnow-keys.json"
if KEYS.exists():
    keys = json.loads(KEYS.read_text(encoding="utf-8"))
else:
    keys = {name: os.urandom(16).hex() for name in ("pmk", "lmk")}
    KEYS.parent.mkdir(parents=True, exist_ok=True)
    with KEYS.open("x", encoding="utf-8") as file:
        json.dump(keys, file)
header = "#pragma once\n// Privado: no publicar este archivo ni los binarios.\n"
for name in ("pmk", "lmk"):
    raw = bytes.fromhex(keys[name])
    if len(raw) != 16:
        raise ValueError("Las claves ESP-NOW deben tener 16 bytes.")
    header += "static const uint8_t LINK_" + name.upper() + "[16] = {" + ",".join(f"0x{v:02x}" for v in raw) + "};\n"
for sketch in ("esp32cam_wifi", "esp32s3_sensors"):
    (ROOT / "firmware" / sketch / "link_keys.h").write_text(header, encoding="utf-8")
source = ROOT / "firmware" / "esp32cam_wifi" / "credentials.h"
target = ROOT / "firmware" / "esp32s3_sensors" / "credentials.h"
if not target.exists():
    shutil.copyfile(source, target)
print("Claves ESP-NOW privadas preparadas en ambas placas; Wi-Fi de la S3 disponible.")
