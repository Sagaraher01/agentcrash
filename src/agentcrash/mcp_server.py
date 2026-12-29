"""Expose the fake shop to an agent over MCP (JSON-RPC on stdin/stdout)."""

import json
import sys
from pathlib import Path

from agentcrash.shop import TOOLS, Shop


def handle(request: dict, shop: Shop) -> dict | None:
    if "id" not in request:
        return None  # Notifications get no reply.
    method, params = request.get("method"), request.get("params") or {}
    reply: dict = {"jsonrpc": "2.0", "id": request["id"]}
    if method == "initialize":
        reply["result"] = {
            "protocolVersion": params.get("protocolVersion", "2025-06-18"),
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "shop", "version": "0.1.0"},
        }
    elif method == "ping":
        reply["result"] = {}
    elif method == "tools/list":
        reply["result"] = {"tools": TOOLS}
    elif method == "tools/call":
        result = shop.call(params.get("name", ""), params.get("arguments") or {})
        reply["result"] = {
            "content": [{"type": "text", "text": json.dumps(result)}],
            "isError": "error" in result,
        }
    else:
        reply["error"] = {"code": -32601, "message": f"Method not found: {method}"}
    return reply


def main() -> None:
    log = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    shop = Shop(log, guarded="--guarded" in sys.argv[2:])
    for line in sys.stdin:
        if not line.strip():
            continue
        response = handle(json.loads(line), shop)
        if response is not None:
            print(json.dumps(response), flush=True)


if __name__ == "__main__":
    main()
