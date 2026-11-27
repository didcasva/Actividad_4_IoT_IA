"""Interoperabilidad con SDK oficial y pruebas HTTP contra la placa fisica, sin datos simulados."""
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import time
from urllib.error import HTTPError
from urllib.request import Request, build_opener, ProxyHandler
import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.client.stdio import stdio_client, StdioServerParameters
import sys

ROOT = Path(__file__).resolve().parents[1]
TOOLS = {"get_sensor_readings", "get_model_predictions", "get_device_status", "get_alarm_state"}


async def inspect_session(streams, record):
    async with ClientSession(*streams, read_timeout_seconds=10) as client:
        initialized = await client.initialize()
        record["initialize"] = initialized.model_dump(by_alias=True, mode="json", exclude_none=True)
        listed = await client.list_tools()
        assert {tool.name for tool in listed.tools} == TOOLS
        record["tools"] = listed.model_dump(by_alias=True, mode="json", exclude_none=True)
        record["readings"] = {}
        for name in sorted(TOOLS):
            result = await client.call_tool(name, {})
            dumped = result.model_dump(by_alias=True, mode="json", exclude_none=True)
            assert not dumped.get("isError", False)
            data = dumped["structuredContent"]
            assert json.loads(dumped["content"][0]["text"]) == data
            record["readings"][name] = data
        sensors = record["readings"]["get_sensor_readings"]
        assert sensors["dht"]["valid"] and sensors["imu"]["valid"]
        assert len(sensors["imu"]["accel_m_s2"]) == len(sensors["imu"]["gyro_rad_s"]) == 3
        first_seq = sensors["imu"]["seq"]
        await asyncio.sleep(.12)
        result = await client.call_tool("get_sensor_readings", {})
        later = result.model_dump(by_alias=True, mode="json")["structuredContent"]
        assert later["boot_id"] == sensors["boot_id"] and later["imu"]["seq"] > first_seq
        record["later_reading"] = later


def http_checks(config):
    opener = build_opener(ProxyHandler({}))
    normal = {"Authorization": "Bearer "+config["token"], "Content-Type": "application/json",
              "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-11-25"}
    cases = [
        ("unauthorized", "POST", b'{}', {"Authorization": "Bearer invalid"}, 401, None),
        ("foreign_origin", "POST", b'{}', {"Origin": "https://untrusted.invalid"}, 403, None),
        ("no_get_stream", "GET", None, {}, 405, None),
        ("bad_version", "POST", b'{}', {"MCP-Protocol-Version": "invalid"}, 400, None),
        ("oversize", "POST", b' '*2049, {}, 413, None),
        ("invalid_json", "POST", b'{', {}, 400, -32700),
        ("unknown_method", "POST", b'{"jsonrpc":"2.0","id":9,"method":"unknown"}', {}, 200, -32601),
        ("invalid_arguments", "POST", b'{"jsonrpc":"2.0","id":10,"method":"tools/call","params":{"name":"get_sensor_readings","arguments":{"bad":1}}}', {}, 200, -32602),
    ]
    records = []
    for name, method, data, extra, expected, rpc_code in cases:
        request = Request(config["url"], data=data, headers=normal|extra, method=method)
        try:
            with opener.open(request, timeout=5) as response:
                status, body = response.status, response.read()
        except HTTPError as error:
            status, body = error.code, error.read()
        assert status == expected, (name, status)
        if rpc_code:
            assert json.loads(body)["error"]["code"] == rpc_code
        records.append({"case": name, "status": status, "passed": True})
    return records


async def main():
    config = json.loads((ROOT/".secrets/mcp-access.json").read_text(encoding="utf-8"))
    record = {"started_at_utc": datetime.now(timezone.utc).isoformat(), "sdk": "mcp==2.3.0",
              "device_url": config["url"], "synthetic_data_published": False, "status": "running"}
    folder = ROOT/".secrets/mcp-verification"/datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    folder.mkdir(parents=True)
    try:
        async with httpx2.AsyncClient(headers={"Authorization": "Bearer "+config["token"]}, timeout=8, trust_env=False) as http:
            async with streamable_http_client(config["url"], http_client=http) as streams:
                record["http"] = {}
                await inspect_session(streams, record["http"])
        params = StdioServerParameters(command=sys.executable, args=[str(ROOT/"scripts/mcp_stdio_bridge.py")])
        async with stdio_client(params) as streams:
            record["stdio_bridge"] = {}
            await inspect_session(streams, record["stdio_bridge"])
        record["http_checks"] = http_checks(config)
        record["status"] = "passed"
        print("MCP fisico: SDK oficial por HTTP y stdio, cuatro herramientas y ocho comprobaciones HTTP correctas.")
    except BaseException as error:
        record["status"] = "failed"
        record["error_type"] = type(error).__name__
        raise
    finally:
        record["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        (folder/"verification.json").write_text(json.dumps(record, indent=2)+"\n", encoding="utf-8")
        print("Registro:", folder/"verification.json")


if __name__ == "__main__":
    asyncio.run(main())
