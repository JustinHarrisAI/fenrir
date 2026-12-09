"""Google Maps through the open-source gosom/google-maps-scraper Docker image. Free; needs Docker.

Off unless FENRIR_GOSOM=1, because it is slow (minutes a query) and needs Docker.
"""
from __future__ import annotations

import csv
import os
import subprocess
import tempfile
from pathlib import Path

NAME = "maps"
IMAGE = os.environ.get("FENRIR_GOSOM_IMAGE", "gosom/google-maps-scraper:latest")


def available() -> bool:
    return os.environ.get("FENRIR_GOSOM") == "1" and os.environ.get("FENRIR_OFFLINE") != "1"


def search(lane, term, c) -> list:
    if term is None:
        return []
    depth = os.environ.get("FENRIR_GOSOM_DEPTH", "2")
    docker = os.environ.get("FENRIR_DOCKER", "docker").split()
    with tempfile.TemporaryDirectory() as d:
        Path(d, "q.txt").write_text(f"{term} near {c['name']}\n")
        os.chmod(d, 0o777)
        cmd = docker + ["run", "--rm", "-v", f"{d}:/w", IMAGE, "-input", "/w/q.txt", "-results", "/w/out.csv",
                        "-depth", depth, "-exit-on-inactivity", "3m", "-lang", "en"]
        subprocess.run(cmd, check=False, timeout=int(os.environ.get("FENRIR_GOSOM_TIMEOUT", "600")),
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        out = Path(d, "out.csv")
        if not out.exists():
            return []
        rows = []
        for r in csv.DictReader(out.open(newline="", encoding="utf-8", errors="replace")):
            if not r.get("title"):
                continue
            rows.append({
                "name": r["title"].strip(), "website": r.get("website", ""), "phone": r.get("phone", ""),
                "email": (r.get("emails") or "").split(",")[0].strip(), "address": r.get("address", ""),
                "city": "", "region": "", "postcode": "",
                "lat": float(r["latitude"]) if r.get("latitude") else None,
                "lng": float(r["longitude"]) if r.get("longitude") else None,
                "category": r.get("category", ""), "source": NAME,
                "source_id": f"maps:{r.get('place_id') or r.get('cid')}" if (r.get('place_id') or r.get('cid')) else "",
                "place_id": r.get("place_id", ""), "rating": r.get("review_rating", ""),
                "reviews": r.get("review_count", ""),
            })
        return rows
