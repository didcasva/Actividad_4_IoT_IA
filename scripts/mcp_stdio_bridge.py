"""Transporte stdio -> MCP HTTP de la S3. Las herramientas se ejecutan en el ESP32."""
import argparse
import json
from pathlib import Path
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler

ROOT = Path(__file__).resolve().parents[1]


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT/".secrets/mcp-access.json")
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    opener = build_opener(ProxyHandler({}), NoRedirect())
    protocol = None
    for raw in sys.stdin.buffer:
        message = None
        try:
            if len(raw) > 2048:
                raise ValueError("request_limit_2048")
            message = json.loads(raw)
            headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                       "Authorization": "Bearer "+config["token"]}
            if protocol:
                headers["MCP-Protocol-Version"] = protocol
            request = Request(config["url"], data=raw, headers=headers, method="POST")
            with opener.open(request, timeout=8) as response:
                body = response.read(32769)
                if len(body) > 32768:
                    raise ValueError("response_limit")
                if body:
                    result = json.loads(body)
                    if message.get("method") == "initialize":
                        protocol = result.get("result", {}).get("protocolVersion")
                    print(json.dumps(result, ensure_ascii=True, separators=(",", ":")), flush=True)
        except (HTTPError, URLError, ValueError, TimeoutError, OSError) as error:
            # No exception text: URLs and headers must never leak into MCP output/logs.
            code = getattr(error, "code", None)
            text = "ESP32 MCP HTTP "+str(code) if code else "ESP32 MCP unavailable or invalid message"
            print(text, file=sys.stderr, flush=True)
            if isinstance(message, dict) and message.get("id") is not None:
                print(json.dumps({"jsonrpc": "2.0", "id": message["id"],
                                  "error": {"code": -32000, "message": text}}), flush=True)


if __name__ == "__main__":
    main()
