"""OpenStreetMap through the public Overpass API. Free, keyless, ODbL data."""
from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request

from ..geo import UA

NAME = "osm"
ENDPOINTS = [e for e in os.environ.get("FENRIR_OVERPASS", "https://overpass-api.de/api/interpreter,https://overpass.kumi.systems/api/interpreter").split(",") if e]


def available() -> bool:
    return os.environ.get("FENRIR_OSM", "1") != "0" and os.environ.get("FENRIR_OFFLINE") != "1"


def query(tags: list, c: dict) -> str:
    parts = []
    for t in tags:
        sel = "".join(f'["{k}"="{v}"]' for k, v in t.items())
        parts.append(f'nwr{sel}(around:{c["radius_m"]},{c["lat"]},{c["lng"]});')
    return f'[out:json][timeout:60];({"".join(parts)});out center tags;'


def _post(q: str) -> dict:
    last = None
    for ep in ENDPOINTS:  # one try per mirror, so a slow Overpass costs a pass, not the night
        try:
            req = urllib.request.Request(ep, data=urllib.parse.urlencode({"data": q}).encode(),
                                         headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=int(os.environ.get("FENRIR_OSM_TIMEOUT", "75"))) as r:
                return json.loads(r.read())
        except Exception as e:  # rate limit or timeout: try the mirror
            last = e
            time.sleep(3)
    raise RuntimeError(f"overpass failed on every endpoint: {last}")


def to_lead(el: dict) -> dict | None:
    t = el.get("tags") or {}
    name = t.get("name")
    if not name:
        return None
    lat = el.get("lat") or (el.get("center") or {}).get("lat")
    lng = el.get("lon") or (el.get("center") or {}).get("lon")
    street = " ".join(x for x in (t.get("addr:housenumber"), t.get("addr:street")) if x)
    return {
        "name": name.strip(), "website": t.get("website") or t.get("contact:website") or "",
        "phone": t.get("phone") or t.get("contact:phone") or "",
        "email": t.get("email") or t.get("contact:email") or "",
        "address": street, "city": t.get("addr:city", ""), "region": t.get("addr:state", ""),
        "postcode": t.get("addr:postcode", ""), "lat": lat, "lng": lng,
        "category": next((f"{k}={t[k]}" for k in ("office", "shop", "amenity", "craft", "healthcare", "leisure", "tourism") if k in t), ""),
        "source": NAME, "source_id": f'osm:{el["type"]}/{el["id"]}',
    }


def search(lane, term, c) -> list:
    """OSM matches by tag, not by search term, so a lane's OSM pass runs once per area (term is None)."""
    if term is not None or not lane.osm:
        return []
    data = _post(query(lane.osm, c))
    return [x for x in (to_lead(e) for e in data.get("elements", [])) if x]
