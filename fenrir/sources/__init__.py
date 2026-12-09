"""Lead sources. Each source has `available()` and `search(lane, term, area) -> list[dict]`.

Free sources run first. Paid sources switch on only when their key (and a spend cap) is present.
"""
from . import osm, gosom, apify, fixture

ORDER = [fixture, osm, gosom, apify]


def enabled():
    return [s for s in ORDER if s.available()]
