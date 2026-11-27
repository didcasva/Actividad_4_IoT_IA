"""Copia solo SSID y clave del firmware privado de Actividad 3, sin mostrarlos."""

import argparse
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT.parent / "Taller 3" / "Actividad3-Iot" / "firmware" / "aws_esp32" / "credentials.h"


def c_string(source, name):
    match = re.search(r"\b" + re.escape(name) + r'\s*(?:\[\s*\])?\s*=\s*("(?:\\.|[^"\\])*")\s*;', source)
    if not match or match[1] == '""':
        raise ValueError(f"No se encontro un valor valido para {name}.")
    return match[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=SOURCE)
    args = parser.parse_args()
    target = ROOT / "firmware" / "esp32cam_wifi" / "credentials.h"
    if target.exists():
        print("Se conserva credentials.h existente. Los valores permanecen privados.")
        return
    source = args.source.read_text(encoding="utf-8-sig")
    ssid, password = c_string(source, "ssid"), c_string(source, "password")
    target.write_text("#pragma once\n// Configuracion privada; excluida de Git.\n"
                      f"static const char WIFI_SSID[] = {ssid};\n"
                      f"static const char WIFI_PASSWORD[] = {password};\n", encoding="utf-8")
    print("Configuracion Wi-Fi creada a partir de Actividad 3. No se muestran credenciales.")


if __name__ == "__main__":
    main()
