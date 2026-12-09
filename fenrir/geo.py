"""Turn an area name into a search circle. Free: OpenStreetMap Nominatim, cached, 1 request a second."""
from __future__ import annotations

import json
import math
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path

UA = os.environ.get("FENRIR_USER_AGENT", "fenrir-hunt/0.1 (+https://github.com/JustinHarrisAI/fenrir)")
CACHE = Path(os.environ.get("FENRIR_CACHE", Path.home() / ".cache" / "fenrir"))
_last = [0.0]


def _get(url: str, timeout=60) -> bytes:
    wait = 1.1 - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    _last[0] = time.time()
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def circle(area: str, radius_mi: float) -> dict:
    """{'name', 'lat', 'lng', 'radius_m'} for a place name like 'Henderson, NV'."""
    if os.environ.get("FENRIR_OFFLINE") == "1":  # evals and CI: no lookups, a stable fake point per name
        h = sum(map(ord, area))
        return {"name": area, "lat": 30 + h % 15, "lng": -120 + h % 40, "radius_m": int(radius_mi * 1609.34)}
    if area.startswith("@"):  # '@lat,lng' pins a point without a lookup
        lat, lng = (float(x) for x in area[1:].split(","))
        return {"name": area, "lat": lat, "lng": lng, "radius_m": int(radius_mi * 1609.34)}
    CACHE.mkdir(parents=True, exist_ok=True)
    key = CACHE / ("geo-" + "".join(c if c.isalnum() else "_" for c in area.lower()) + ".json")
    if key.exists():
        hit = json.loads(key.read_text())
    else:
        q = urllib.parse.urlencode({"q": area, "format": "json", "limit": 1, "countrycodes": "us"})
        res = json.loads(_get("https://nominatim.openstreetmap.org/search?" + q))
        if not res:
            raise LookupError(f"area not found: {area}")
        hit = {"lat": float(res[0]["lat"]), "lng": float(res[0]["lon"])}
        key.write_text(json.dumps(hit))
    return {"name": area, "lat": hit["lat"], "lng": hit["lng"], "radius_m": int(radius_mi * 1609.34)}


def miles_between(a, b) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 3958.8 * 2 * math.asin(math.sqrt(h))
