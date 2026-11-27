"""Genera un token privado para el MCP local; no imprime credenciales."""
import argparse
import json
from pathlib import Path
import secrets
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://192.168.20.154:8080/mcp")
    args = parser.parse_args()
    url = urlsplit(args.url)
    if url.scheme != "http" or url.path != "/mcp" or url.username or url.password:
        parser.error("Usar la URL HTTP local del MCP de la S3.")
    path = ROOT / ".secrets/mcp-access.json"
    config = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"token": secrets.token_hex(32)}
    config["url"] = args.url
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(config, indent=2)+"\n", encoding="utf-8")
    header = ROOT / "firmware/esp32s3_sensors/mcp_access.h"
    text = '#pragma once\n// Privado: generado por setup_mcp.py.\nconstexpr char MCP_TOKEN[] = '+json.dumps(config["token"])+ ';\n'
    if not header.exists() or header.read_text(encoding="utf-8") != text:
        header.write_text(text, encoding="utf-8")
    print("Configuracion MCP privada preparada; token omitido.")


if __name__ == "__main__":
    main()
