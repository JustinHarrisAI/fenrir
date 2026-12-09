#!/bin/sh
# Start the Fenrir MCP server from a plugin install: a private venv next to the plugin holds its one
# dependency (PyYAML), so nothing is installed into the user's own Python.
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VENV="${FENRIR_VENV:-$ROOT/.venv}"
if [ ! -x "$VENV/bin/python" ]; then
  python3 -m venv "$VENV" >&2
  "$VENV/bin/python" -m pip install --quiet -e "$ROOT" >&2
fi
exec "$VENV/bin/python" -m fenrir.mcp_server
