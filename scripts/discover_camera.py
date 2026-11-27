"""Localiza ruta-salud-cam.local por mDNS y verifica su identidad por HTTP."""
import argparse
from datetime import datetime, timezone
import ipaddress
import json
from pathlib import Path
import socket
import struct
import time
from urllib.request import build_opener, ProxyHandler

ROOT = Path(__file__).resolve().parents[1]
HOST = "ruta-salud-cam.local"
CAMERA_MAC = "58:2a:bd:79:70:c8"


def dns_name(data, offset):
    labels, seen, end = [], set(), None
    while offset < len(data) and offset not in seen:
        seen.add(offset)
        size = data[offset]
        if size & 0xc0 == 0xc0:
            if offset+1 >= len(data):
                break
            if end is None:
                end = offset+2
            offset = ((size & 0x3f) << 8) | data[offset+1]
            continue
        offset += 1
        if not size:
            return ".".join(labels).lower(), end if end is not None else offset
        if size > 63 or offset+size > len(data):
            break
        labels.append(data[offset:offset+size].decode("ascii"))
        offset += size
    raise ValueError("Nombre DNS incompleto o circular.")


def addresses(data):
    if len(data) < 12:
        return []
    identifier, flags, questions, answers, authorities, additional = struct.unpack_from("!6H", data)
    if identifier != 0x5253 or not flags & 0x8000 or questions > 8 or answers+authorities+additional > 128:
        return []
    offset, found = 12, []
    for _ in range(questions):
        _, offset = dns_name(data, offset)
        offset += 4
    for _ in range(answers+authorities+additional):
        owner, offset = dns_name(data, offset)
        kind, cls, _, length = struct.unpack_from("!HHIH", data, offset)
        offset += 10
        if offset+length > len(data):
            raise ValueError("Registro DNS incompleto.")
        if owner == HOST and kind == 1 and cls & 0x7fff == 1 and length == 4:
            address = ipaddress.IPv4Address(data[offset:offset+4])
            if address.is_private and not address.is_loopback:
                found.append(str(address))
        offset += length
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interface", required=True, help="IPv4 de la interfaz local del PC.")
    args = parser.parse_args()
    interface = str(ipaddress.IPv4Address(args.interface))
    name = b"".join(bytes([len(label)])+label.encode("ascii") for label in HOST.split("."))+b"\0"
    # Consulta mDNS desde puerto efimero: respuesta unicast de compatibilidad,
    # RFC 6762 seccion 6.7. Todo permanece en la interfaz LAN indicada.
    query = struct.pack("!6H", 0x5253, 0, 1, 0, 0, 0)+name+struct.pack("!HH", 1, 1)
    found = set()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP) as sock:
        sock.bind((interface, 0))
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(interface))
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
        sock.settimeout(0.5)
        for _ in range(3):
            sock.sendto(query, ("224.0.0.251", 5353))
            deadline = time.monotonic()+1.5
            while time.monotonic() < deadline:
                try:
                    data, _ = sock.recvfrom(9000)
                except socket.timeout:
                    continue
                try:
                    found.update(addresses(data))
                except (ValueError, UnicodeError, struct.error):
                    continue
                if found:
                    break
            if found:
                break
    opener = build_opener(ProxyHandler({}))
    for address in sorted(found):
        url = f"http://{address}"
        try:
            with opener.open(url+"/status", timeout=5) as response:
                device = json.load(response)
            if device.get("espnow", {}).get("mac") != CAMERA_MAC:
                continue
            record = {"checked_at_utc": datetime.now(timezone.utc).isoformat(), "hostname": HOST,
                      "url": url, "mac": CAMERA_MAC, "firmware": device.get("firmware"),
                      "boot_id": device.get("boot_id")}
            output = ROOT / ".secrets" / "camera-address.json"
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps(record, indent=2), encoding="utf-8")
            print(json.dumps(record, indent=2))
            return
        except (OSError, ValueError):
            continue
    raise RuntimeError("La CAM no respondio a mDNS/HTTP en la interfaz indicada.")


if __name__ == "__main__":
    main()
