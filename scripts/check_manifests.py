"""The plugin, marketplace and MCP registry manifests parse, agree on the version, and point at real files."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
version = re.search(r'__version__ = "([^"]+)"', (ROOT / "fenrir" / "__init__.py").read_text()).group(1)
py = re.search(r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(), re.M).group(1)
plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())
market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
server = json.loads((ROOT / "server.json").read_text())
errors = []
for name, v in (("pyproject", py), ("plugin.json", plugin["version"]), ("server.json", server["version"]),
                ("server.json package", server["packages"][0]["version"]),
                ("marketplace.json", market["plugins"][0].get("version"))):
    if v != version:
        errors.append(f"{name} version {v} != package {version}")
if not (ROOT / plugin["skills"] / "fenrir" / "SKILL.md").is_file():
    errors.append("plugin skills path has no fenrir/SKILL.md")
if not (ROOT / "scripts" / "mcp.sh").is_file():
    errors.append("plugin MCP entry scripts/mcp.sh missing")
if not re.fullmatch(r"[a-z0-9.-]+/[a-z0-9._-]+", server["name"]):
    errors.append(f"server.json name {server['name']} must be lowercase reverse-DNS/name")
if market["plugins"][0]["name"] != plugin["name"]:
    errors.append("marketplace entry name differs from plugin name")
if not re.search(r"(?m)^name: fenrir$", (ROOT / "skills" / "fenrir" / "SKILL.md").read_text()):
    errors.append("SKILL.md frontmatter name is not fenrir")
print("manifests:", "ok" if not errors else "; ".join(errors))
sys.exit(1 if errors else 0)
