"""Descubre las herramientas con el cliente MCP nativo de Codex, sin iniciar otro agente."""
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]


async def main():
    codex = shutil.which("codex")
    if not codex:
        raise SystemExit("Codex CLI no esta instalado.")
    folder = ROOT/".secrets/codex-mcp-client"
    folder.mkdir(exist_ok=True)
    record = {"started_at_utc": datetime.now(timezone.utc).isoformat(), "status": "running",
              "server_name": "ruta-salud-esp32", "agent_turns_started": 0}
    log = (folder/"app-server.log").open("wb")
    process = await asyncio.create_subprocess_exec(codex, "app-server", "--stdio", cwd=ROOT,
                                                  stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                                                  stderr=log)

    async def request(number, method, params):
        message = {"id": number, "method": method, "params": params}
        process.stdin.write((json.dumps(message)+"\n").encode())
        await process.stdin.drain()
        while True:
            line = await asyncio.wait_for(process.stdout.readline(), timeout=35)
            if not line:
                raise RuntimeError("Codex app-server termino antes de responder.")
            value = json.loads(line)
            if value.get("id") == number:
                if "error" in value:
                    raise RuntimeError("Codex RPC: "+json.dumps(value["error"]))
                return value["result"]

    try:
        record["initialize"] = await request(1, "initialize", {"clientInfo": {"name": "ruta_salud_mcp_check", "version": "1.0.0"}, "capabilities": {"experimentalApi": True}})
        process.stdin.write(b'{"method":"initialized"}\n')
        await process.stdin.drain()
        record["inventory"] = await request(2, "mcpServerStatus/list", {"serverName": "ruta-salud-esp32", "detail": "toolsAndAuthOnly"})
        servers = record["inventory"]["data"]
        assert len(servers) == 1 and servers[0]["name"] == "ruta-salud-esp32"
        assert servers[0].get("toolsError") is None
        assert set(servers[0]["tools"]) == {"get_sensor_readings", "get_model_predictions", "get_device_status", "get_alarm_state"}
        assert servers[0]["serverInfo"]["version"] == "ruta-salud-sensors-v8-mcp-alarms-espnow"
        record["status"] = "native_codex_discovery_passed"
        print(json.dumps(record["inventory"], ensure_ascii=True))
    finally:
        record["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        (folder/"verification.json").write_text(json.dumps(record, indent=2)+"\n", encoding="utf-8")
        process.stdin.close()
        try:
            await asyncio.wait_for(process.wait(), timeout=5)
        except TimeoutError:
            process.terminate()
            await process.wait()
        log.close()


if __name__ == "__main__":
    asyncio.run(main())
