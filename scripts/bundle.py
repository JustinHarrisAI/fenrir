"""Build dist/fenrir.pyz: the whole agent as one file. Runs anywhere Python 3.10+ runs: python3 fenrir.pyz hunt ..."""
import shutil
import subprocess
import sys
import tempfile
import zipapp
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
with tempfile.TemporaryDirectory() as d:
    stage = Path(d) / "app"
    shutil.copytree(ROOT / "fenrir", stage / "fenrir", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    # Vendor the one dependency (pure-Python PyYAML) so the file needs nothing installed.
    subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--no-compile", "--target", str(stage),
                    "--no-binary", "pyyaml", "--config-settings", "--global-option=--without-libyaml", "pyyaml>=6"], check=False)
    if not (stage / "yaml").exists():
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--no-compile", "--target", str(stage), "pyyaml>=6"], check=True)
    for so in stage.rglob("*.so"):
        so.unlink()  # keep it pure Python; PyYAML falls back without its C extension
    (ROOT / "dist").mkdir(exist_ok=True)
    out = ROOT / "dist" / "fenrir.pyz"
    zipapp.create_archive(stage, out, interpreter="/usr/bin/env python3", main="fenrir.cli:main")
    print(out, out.stat().st_size, "bytes")
