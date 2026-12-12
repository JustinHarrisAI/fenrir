"""Business profile: who to hunt, where, and when a lane is hunted out.

Write business-profile.yaml with `fenrir onboard`, or point --profile at any file that
follows the same schema. Nothing here knows where the file came from.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

DEFAULT_SATURATION = {"window_runs": 3, "min_new_unique_rate": 0.10, "max_dupe_rate": 0.85}
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")


@dataclass
class Lane:
    id: str
    priority: int
    scope: str  # local | national
    terms: list
    osm: list
    fit_tag: str
    audience: str
    areas: list = field(default_factory=list)
    naics: list = field(default_factory=list)
    titles: list = field(default_factory=list)
    exclude_name_regex: str = ""
    teardown_filter: dict | None = None
    why: str = ""
    saturation: dict = field(default_factory=lambda: dict(DEFAULT_SATURATION))

    @property
    def require_website(self) -> bool:
        """teardown_filter.require_website: true drops targets with no usable website URL. Default false."""
        return bool((self.teardown_filter or {}).get("require_website", False))

    @property
    def max_score(self) -> int | float:
        """teardown_filter.max_score: targets scoring above it are skipped. Default 50."""
        return (self.teardown_filter or {}).get("max_score", 50)

    def excluded(self, name: str) -> bool:
        return bool(self.exclude_name_regex) and re.search(self.exclude_name_regex, name or "", re.I) is not None


@dataclass
class Profile:
    business: str
    home: str
    radius_mi: float
    lanes: list
    suppress_domains: list = field(default_factory=list)
    budget_per_run_usd: float = 0.0
    path: str = ""

    def lane(self, lane_id: str) -> Lane:
        for ln in self.lanes:
            if ln.id == lane_id:
                return ln
        raise KeyError(lane_id)


def load(path: str | Path) -> Profile:
    p = Path(path)
    raw = yaml.safe_load(p.read_text())
    if not isinstance(raw, dict) or "lanes" not in raw:
        raise ValueError(f"{p}: not a Fenrir profile (needs business, geography, lanes)")
    business = str(raw.get("business", "")).strip()
    if not SLUG.match(business):
        raise ValueError(f"{p}: business must be a lowercase slug, got {business!r}")
    geo = raw.get("geography") or {}
    lanes = []
    for i, ln in enumerate(raw["lanes"]):
        sat = dict(DEFAULT_SATURATION)
        sat.update(ln.get("saturation") or {})
        lanes.append(Lane(
            id=ln["id"], priority=int(ln.get("priority", i + 1)), scope=ln.get("scope", "local"),
            terms=list(ln.get("terms") or []), osm=list(ln.get("osm") or []),
            fit_tag=ln.get("fit_tag") or ln["id"], audience=ln.get("audience", "buyer"),
            areas=list(ln.get("areas") or []), naics=[str(n) for n in (ln.get("naics") or [])],
            titles=list(ln.get("titles") or []), exclude_name_regex=ln.get("exclude_name_regex") or "",
            teardown_filter=ln.get("teardown_filter"), why=ln.get("why", ""), saturation=sat,
        ))
        if not lanes[-1].terms and not lanes[-1].osm:
            raise ValueError(f"{p}: lane {ln['id']} has neither terms nor osm tags")
    lanes.sort(key=lambda x: x.priority)
    return Profile(
        business=business, home=geo.get("home", ""), radius_mi=float(geo.get("radius_mi", 25)),
        lanes=lanes, suppress_domains=[d.lower() for d in raw.get("suppress_domains") or []],
        budget_per_run_usd=float(raw.get("budget_per_run_usd") or 0), path=str(p),
    )


def write(path: str | Path, business: str, home: str, radius_mi: float, lanes: list, suppress=()) -> Path:
    """Used by `fenrir onboard`. lanes: list of dicts in the lane schema."""
    doc = {
        "version": 1, "business": business,
        "geography": {"home": home, "radius_mi": radius_mi},
        "budget_per_run_usd": 0, "suppress_domains": list(suppress), "lanes": lanes,
    }
    p = Path(path)
    p.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True))
    load(p)  # validate what we wrote
    return p
