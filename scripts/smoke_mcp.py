"""Smoke test for the MCP server: handshake, tools/list, one fenrir_hunt call. Exit 1 on any problem."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "fenrir-smoke", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "fenrir_hunt", "arguments": {"profile": str(ROOT / "profiles" / "dental-agency.yaml"), "max_passes": 6}}}]
with tempfile.TemporaryDirectory() as d:
    p = subprocess.run([sys.executable, "-m", "fenrir.mcp_server"], input="\n".join(map(json.dumps, msgs)) + "\n",
                       capture_output=True, text=True, cwd=ROOT, env=dict(os.environ, FENRIR_OUT=d), timeout=300)
replies = [json.loads(x) for x in p.stdout.splitlines() if x.strip()]
ok = p.returncode == 0 and [r.get("id") for r in replies] == [1, 2, 3] and len(replies[1]["result"]["tools"]) == 4 \
    and not replies[2]["result"].get("isError") and json.loads(replies[2]["result"]["content"][0]["text"])["new"] > 0
print("mcp smoke:", "ok" if ok else f"FAIL rc={p.returncode} stdout={p.stdout[-400:]} stderr={p.stderr[-400:]}")
sys.exit(0 if ok else 1)
