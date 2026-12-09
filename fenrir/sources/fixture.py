"""Offline source for evals and CI: reads <FENRIR_FIXTURES>/<lane id or fit_tag>.json. No network, no keys.

A fixture row with no "term" comes back on the tag pass; a row with a "term" comes back for that term.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

NAME = "fixture"


def available() -> bool:
    return bool(os.environ.get("FENRIR_FIXTURES"))


def search(lane, term, c) -> list:
    base = Path(os.environ["FENRIR_FIXTURES"])
    for stem in (lane.id, lane.fit_tag):
        f = base / f"{stem}.json"
        if f.exists():
            rows = json.loads(f.read_text())
            return [dict(r, source=NAME, source_id=r.get("source_id") or f"fx:{r['name']}")
                    for r in rows if r.get("term") == term]
    return []
