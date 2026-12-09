"""Fenrir as an MCP server (stdio, JSON-RPC 2.0, no dependencies beyond the package).

Register it with any MCP client, for example Claude Code:
  claude mcp add fenrir -- python3 -m fenrir.mcp_server
Tools: fenrir_hunt, fenrir_plan, fenrir_leads, fenrir_onboard.
"""
from __future__ import annotations

import io
import json
import os
import sys
from contextlib import redirect_stdout
from pathlib import Path

from . import __version__, hunt, plan
from . import profile as prof
from .store import FileStore

OUT = os.environ.get("FENRIR_OUT", "fenrir-out")
TOOLS = [
    {"name": "fenrir_hunt", "description": "Run one hunt for a business profile. Returns counts and the strategist's moves.",
     "inputSchema": {"type": "object", "properties": {"profile": {"type": "string"}, "max_passes": {"type": "integer"},
                                                       "max_seconds": {"type": "integer"}}, "required": ["profile"]}},
    {"name": "fenrir_plan", "description": "The hunt plan: lane yields, saturation moves with numbers, metro ranking.",
     "inputSchema": {"type": "object", "properties": {"profile": {"type": "string"}}, "required": ["profile"]}},
    {"name": "fenrir_leads", "description": "The lead book for a profile, newest last.",
     "inputSchema": {"type": "object", "properties": {"profile": {"type": "string"}, "limit": {"type": "integer"}},
                     "required": ["profile"]}},
    {"name": "fenrir_onboard", "description": "Write a business profile from a few answers.",
     "inputSchema": {"type": "object", "properties": {"out": {"type": "string"}, "business": {"type": "string"},
                                                       "home": {"type": "string"}, "radius_mi": {"type": "number"},
                                                       "buyer": {"type": "string", "description": "e.g. 'dental practices'"}},
                     "required": ["business", "home", "buyer"]}},
]


def call(name, args):
    if name == "fenrir_onboard":
        out = Path(args.get("out", "business-profile.yaml"))
        if out.is_absolute() or ".." in out.parts or out.suffix not in (".yaml", ".yml"):
            raise ValueError("out must be a .yaml path inside the working folder")
        if out.exists():
            raise FileExistsError(f"{out} exists; pick another name")
        lane = {"id": args["buyer"].replace(" ", "_"), "priority": 1, "scope": "local", "terms": [args["buyer"]], "osm": [],
                "areas": [args["home"]], "fit_tag": args["buyer"].replace(" ", "_"), "audience": "buyer"}
        p = prof.write(str(out), args["business"], args["home"],
                       float(args.get("radius_mi", 25)), [lane])
        return {"profile": str(p), "next": "add OpenStreetMap tags to the lane's osm list for free tag searches"}
    p = prof.load(args["profile"])
    store = FileStore(OUT, p.business)
    if name == "fenrir_hunt":
        with redirect_stdout(io.StringIO()):
            res = hunt.run(p, store, max_seconds=args.get("max_seconds"), max_passes=args.get("max_passes"), log=lambda *_: None)
        return {k: res[k] for k in ("passes", "found", "new", "dupes", "dropped", "seconds", "files", "moves")}
    if name == "fenrir_plan":
        return {"markdown": plan.render(p, store)}
    if name == "fenrir_leads":
        return {"leads": store.leads()[-int(args.get("limit", 100)):]}
    raise KeyError(name)


def handle(msg):
    mid, method = msg.get("id"), msg.get("method")
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}},
                                                         "serverInfo": {"name": "fenrir", "version": __version__}}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        try:
            out = call(msg["params"]["name"], msg["params"].get("arguments") or {})
            return {"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": json.dumps(out, default=str)}]}}
        except Exception as e:
            return {"jsonrpc": "2.0", "id": mid, "result": {"isError": True, "content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}]}}
    if mid is None:
        return None  # a notification
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"unknown method {method}"}}


def main():
    for line in sys.stdin:
        if not line.strip():
            continue
        reply = handle(json.loads(line))
        if reply is not None:
            sys.stdout.write(json.dumps(reply) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
