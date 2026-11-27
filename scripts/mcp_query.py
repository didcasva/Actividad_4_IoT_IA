"""Consulta herramientas MCP reales para fundamentar una respuesta del cliente de IA."""
import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from mcp import ClientSession
from mcp.client.stdio import stdio_client, StdioServerParameters

ROOT = Path(__file__).resolve().parents[1]


async def query(args):
    record = {"started_at_utc": datetime.now(timezone.utc).isoformat(), "question": args.question,
              "tool_selection": "explicit_by_calling_client", "results": {}, "status": "running"}
    params = StdioServerParameters(command=sys.executable, args=[str(ROOT/"scripts/mcp_stdio_bridge.py")])
    async with stdio_client(params) as streams:
        async with ClientSession(*streams, read_timeout_seconds=10) as client:
            initialized = await client.initialize()
            record["server"] = initialized.model_dump(by_alias=True, mode="json", exclude_none=True)
            listed = await client.list_tools()
            names = {item.name for item in listed.tools}
            for tool in args.tools:
                if tool not in names:
                    raise ValueError("Herramienta no anunciada por la S3: "+tool)
                result = await client.call_tool(tool, {})
                data = result.model_dump(by_alias=True, mode="json", exclude_none=True)
                if data.get("isError"):
                    raise RuntimeError("La herramienta no pudo obtener la lectura.")
                record["results"][tool] = data["structuredContent"]
    record.update(status="queried", finished_at_utc=datetime.now(timezone.utc).isoformat())
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(record, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    # No keyword rules or canned natural-language answer: the caller interprets real results.
    print(json.dumps(record, ensure_ascii=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tools", nargs="+", required=True)
    parser.add_argument("--question", default="")
    parser.add_argument("--output", type=Path)
    asyncio.run(query(parser.parse_args()))


if __name__ == "__main__":
    main()
