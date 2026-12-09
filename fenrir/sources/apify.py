"""Apify Google Maps actor. Paid: on only when APIFY_TOKEN is set AND FENRIR_APIFY_MAX_USD is above 0."""
from __future__ import annotations

import json
import os
import urllib.request

NAME = "apify"
ACTOR = os.environ.get("FENRIR_APIFY_ACTOR", "compass~crawler-google-places")


def available() -> bool:
    try:
        cap = float(os.environ.get("FENRIR_APIFY_MAX_USD", "0"))
    except ValueError:
        cap = 0
    return bool(os.environ.get("APIFY_TOKEN")) and cap > 0 and os.environ.get("FENRIR_OFFLINE") != "1"


def search(lane, term, c) -> list:
    if term is None:
        return []
    body = {"searchStringsArray": [term], "locationQuery": c["name"],
            "maxCrawledPlacesPerSearch": int(os.environ.get("FENRIR_APIFY_MAX_PLACES", "60")), "language": "en"}
    url = (f"https://api.apify.com/v2/acts/{ACTOR}/run-sync-get-dataset-items?timeout=600"
           f"&maxTotalChargeUsd={os.environ['FENRIR_APIFY_MAX_USD']}")
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json",
                                          "Authorization": f"Bearer {os.environ['APIFY_TOKEN']}"})
    with urllib.request.urlopen(req, timeout=660) as r:
        items = json.loads(r.read())
    return [{
        "name": i.get("title", "").strip(), "website": i.get("website") or "", "phone": i.get("phone") or "",
        "email": "", "address": i.get("street") or i.get("address") or "", "city": i.get("city") or "",
        "region": i.get("state") or "", "postcode": i.get("postalCode") or "",
        "lat": (i.get("location") or {}).get("lat"), "lng": (i.get("location") or {}).get("lng"),
        "category": i.get("categoryName") or "", "source": NAME,
        "source_id": f"maps:{i['placeId']}" if i.get("placeId") else "",
        "place_id": i.get("placeId") or "",
    } for i in items if i.get("title")]
