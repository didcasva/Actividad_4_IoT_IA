"""Carga de consultas MCP contra la S3 fisica; ejecutar junto con verify_sensors.py."""
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import time
import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

ROOT = Path(__file__).resolve().parents[1]


async def main():
    config = json.loads((ROOT/".secrets/mcp-access.json").read_text(encoding="utf-8"))
    record = {"status": "running", "started_at_utc": datetime.now(timezone.utc).isoformat(),
              "calls": 0, "duration_s": 32, "last_readings": {}, "synthetic_data_published": False}
    async with httpx2.AsyncClient(headers={"Authorization": "Bearer "+config["token"]}, timeout=8, trust_env=False) as http:
        async with streamable_http_client(config["url"], http_client=http) as streams:
            async with ClientSession(*streams, read_timeout_seconds=10) as client:
                await client.initialize()
                started = time.monotonic()
                boot = None
                while time.monotonic()-started < record["duration_s"]:
                    name = ["get_device_status", "get_sensor_readings", "get_model_predictions", "get_alarm_state"][record["calls"]%4]
                    result = await client.call_tool(name, {})
                    data = result.model_dump(by_alias=True, mode="json")["structuredContent"]
                    if data.get("boot_id"):
                        if boot is None:
                            boot = data["boot_id"]
                            record["first_device_uptime_ms"] = data["uptime_ms"]
                        assert data["boot_id"] == boot
                    record["last_readings"][name] = data
                    record["calls"] += 1
                    await asyncio.sleep(.1)
                record.update(status="passed", boot_id=boot, elapsed_s=time.monotonic()-started,
                              last_device_uptime_ms=record["last_readings"]["get_device_status"]["uptime_ms"])
    record["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
    target = ROOT/".secrets/mcp-concurrent-load.json"
    target.write_text(json.dumps(record, indent=2)+"\n", encoding="utf-8")
    print({k: v for k,v in record.items() if k != "last_readings"})


if __name__ == "__main__":
    asyncio.run(main())
