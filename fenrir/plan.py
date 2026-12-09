"""Write the hunt plan: where the strategist is, every move it made and why, and the metro ranking."""
from __future__ import annotations

import time

from . import strategist


def render(profile, store, top=15) -> str:
    st = store.state()
    runs = store.runs()
    lines = [f"# Hunt plan: {profile.business}", "",
             f"Written {time.strftime('%Y-%m-%d %H:%M')} by `fenrir plan`. The strategist moves on when a lane's "
             "new-unique rate over its last runs falls under the floor, its duplicate rate rises over the ceiling, "
             "or every query for it has run.", ""]
    cur = st.get("current") or {}
    lr = st.get("last_run") or {}
    lines += [f"Now hunting: `{cur.get('lane', 'not started')}` in `{_area(st, cur.get('area', ''))}`. "
              f"Search radius {st.get('radius_mi', profile.radius_mi)} mi. "
              f"Last run: {lr.get('passes', 0)} queries, {lr.get('found', 0)} found, {lr.get('new', 0)} new, "
              f"{lr.get('dupes', 0)} duplicates.", ""]
    book = store.leads()
    mxok = sum(1 for ld in book if "mx_ok" in (ld.get("email_status"), ld.get("generic_status")))
    lines += [f"Lead book: {len(book)} leads, {sum(1 for ld in book if ld.get('email'))} with a person address, "
              f"{sum(1 for ld in book if ld.get('generic_email'))} with a company inbox, {mxok} whose address domain "
              "takes mail (free MX check; not a mailbox check).", "", "## Lanes", "",
              "| Lane | Area | Runs | Found | New | New-unique | Duplicates | Cost per new | State |", "|---|---|---|---|---|---|---|---|---|"]
    sat = {tuple(x) for x in st.get("saturated", [])}
    seen = []
    for r in runs:
        k = (r.get("lane"), r.get("area"))
        if k not in seen:
            seen.append(k)
    for lane_id, area in seen:
        try:
            ln = profile.lane(lane_id)
        except KeyError:
            continue
        s = strategist.lane_stats(runs, lane_id, area, ln.saturation["window_runs"])
        state = "saturated" if (lane_id, area) in sat else ("hunting" if cur == {"lane": lane_id, "area": area} else "open")
        cpn = "free" if s["cost_per_new"] in (None, 0) and s["cost_usd"] == 0 else f"${s['cost_per_new']}"
        lines.append(f"| {lane_id} | {_area(st, area)} | {s['runs']} | {s['found']} | {s['new']} | {s['new_rate']:.0%} | {s['dupe_rate']:.0%} | {cpn} | {state} |")
    lines += ["", "## Moves (newest first)", ""]
    for m in reversed(st.get("moves", [])[-40:]):
        lines.append(f"- {m['ts']} **{m['decision']}**: `{m['lane']}` in `{_area(st, m['area'])}`. {m['reason']}.")
    if not st.get("moves"):
        lines.append("- None yet.")
    for key, ranked in (st.get("metro_rank") or {}).items():
        lines += ["", f"## Metro ranking, NAICS {key} (County Business Patterns {ranked[0]['year'] if ranked else ''})", "",
                  "Fit establishments are employer establishments in these NAICS codes with 5 or more staff. "
                  "Density is fit establishments per 100 square miles of land. Metros under the floor are not ranked.", "",
                  "| Rank | Metro | Fit establishments | Density | Search radius |", "|---|---|---|---|---|"]
        for m in ranked[:top]:
            lines.append(f"| {m['rank']} | {m['name']} | {m['fit']} | {m['density']} | {m['radius_mi']} mi |")
    return "\n".join(lines) + "\n"


def _area(st, area):
    if area and area.startswith("metro:"):
        cbsa = area.split(":", 1)[1]
        for ranked in (st.get("metro_rank") or {}).values():
            for m in ranked:
                if m["cbsa"] == cbsa:
                    return m["name"]
    return area or "-"
