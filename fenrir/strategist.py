"""The hunt strategist: per lane, is it hunted out, and if so where next.

Per lane and area it reads the last N runs (N = the lane's saturation.window_runs) and works out
the new-unique rate (new leads / leads found), the duplicate rate (already-known / found) and cost
per new lead. A lane-area under threshold is logged "lane saturated" with those numbers and the
strategist moves on: next area, then next lane, then (national lanes) the next-ranked metro, then
(local only) a wider radius. It never returns "nothing to do".
"""
from __future__ import annotations

import re
import time

from . import geo, metros

RADIUS_STEP, RADIUS_CAP = 1.5, 120


def lane_stats(runs, lane_id, area, window) -> dict:
    mine = [r for r in runs if r.get("lane") == lane_id and r.get("area") == area and r.get("status") == "ok"]
    by_run = {}
    for r in mine:
        by_run.setdefault(r.get("run_id"), []).append(r)
    recent = sorted(by_run.values(), key=lambda rs: rs[0].get("ts", ""))[-window:]
    found = sum(r.get("found", 0) for rs in recent for r in rs)
    new = sum(r.get("new", 0) for rs in recent for r in rs)
    dupes = sum(r.get("dupes", 0) for rs in recent for r in rs)
    cost = sum(float(r.get("cost_usd", 0) or 0) for rs in recent for r in rs)
    done = {r.get("pass") for r in mine}
    return {"runs": len(recent), "found": found, "new": new, "dupes": dupes, "cost_usd": round(cost, 2),
            "new_rate": round(new / found, 3) if found else 0.0,
            "dupe_rate": round(dupes / found, 3) if found else 0.0,
            "cost_per_new": round(cost / new, 2) if new else None, "passes_done": done}


def saturated(stats, sat, all_passes) -> tuple[bool, str]:
    exhausted = all_passes and set(all_passes) <= stats["passes_done"]
    low = stats["new_rate"] < sat["min_new_unique_rate"] or stats["dupe_rate"] > sat["max_dupe_rate"]
    if stats["runs"] >= sat["window_runs"] and low:
        return True, f"last {stats['runs']} runs under threshold"
    if exhausted:
        return True, "every query for this lane in this area has run, so a rerun would only return duplicates"
    return False, ""


def areas_for(profile, lane, state) -> list:
    """Local lanes: their areas (or home). National lanes: metros ranked by fit density, home metro skipped."""
    if lane.scope != "national":
        return list(lane.areas or [profile.home])
    cache = state.setdefault("metro_rank", {})
    key = ",".join(sorted(lane.naics))
    if key not in cache:
        ranked = metros.rank(lane.naics)
        cache[key] = [{k: m[k] for k in ("cbsa", "name", "lat", "lng", "radius_mi", "fit", "density", "rank", "year")} for m in ranked]
    home = state.get("home_point")
    out = []
    for m in cache[key]:
        if home and _miles(home, (m["lat"], m["lng"])) < profile.radius_mi + m["radius_mi"]:
            continue  # the local lanes already cover the home metro
        out.append(f"metro:{m['cbsa']}")
    return out


def is_osm_pass(pass_id: str) -> bool:
    """OSM (and the offline fixture standing in for it) is map-circle based; every other source is text based."""
    return pass_id.split("|", 1)[0] in ("osm", "fixture")


def pending_passes(all_passes, runs, lane_id, area) -> list:
    """Configured passes with no successful run yet for this lane-area (an errored pass is still pending)."""
    done = {r.get("pass") for r in runs
            if r.get("lane") == lane_id and r.get("area") == area and r.get("status") == "ok"}
    return [p for p in all_passes if p not in done]


def _miles(a, b):
    from .geo import miles_between
    return miles_between(a, b)


def next_target(profile, store, passes_for, exclude=frozenset()) -> dict | None:
    """Pick the lane and area to hunt now. passes_for(lane, area) -> list of pass ids for that lane-area.

    exclude: lane-areas already worked this run. Returns {'lane', 'area', 'moves'}, or None when every
    open lane-area has been worked this run (the night is done, nothing is hunted out)."""
    st = store.state()
    runs = store.runs()
    sat_set = set(tuple(x) for x in st.get("saturated", []))
    moves = []
    for _round in range(8):
        worked = False
        for lane in profile.lanes:
            for area in areas_for(profile, lane, st):
                if (lane.id, area) in exclude:
                    worked = True
                    continue
                pending = pending_passes(passes_for(lane, area), runs, lane.id, area)
                if (lane.id, area) in sat_set:
                    if not pending:
                        continue
                    # The pass list grew since this lane-area saturated (for example Maps passes added after an
                    # OSM-only pass): the new passes have not run, so the old numbers say nothing about them.
                    sat_set.discard((lane.id, area))
                    moves.append({"ts": _now(), "lane": lane.id, "area": area, "decision": "lane reopened",
                                  "reason": f"{len(pending)} configured pass(es) have not run here yet, e.g. {pending[0]}",
                                  "numbers": {"pending": len(pending)}})
                # Overlap is judged on OSM ground only: Maps (gosom) queries are text ("term near <area>"), so a
                # nearby hunted area never makes them duplicates. Skip an area only when nothing but OSM is left.
                inside = None
                if pending and all(is_osm_pass(p) for p in pending):
                    inside = covered_by(lane, area, runs, st.get("radius_mi", profile.radius_mi))
                if inside:
                    sat_set.add((lane.id, area))
                    moves.append({"ts": _now(), "lane": lane.id, "area": area, "decision": "area covered",
                                  "reason": f"its center is {inside[1]} mi from {inside[0]}, already hunted at "
                                            f"{inside[2]} mi, so its queries would only return duplicates",
                                  "numbers": {"miles_apart": inside[1], "radius_mi": inside[2]}})
                    continue
                stats = lane_stats(runs, lane.id, area, lane.saturation["window_runs"])
                is_sat, why = saturated(stats, lane.saturation, passes_for(lane, area))
                if is_sat and pending and any(not is_osm_pass(p) for p in pending) and stats["passes_done"]:
                    is_sat = False  # unmeasured Maps passes are still to run; low rates so far came from other passes
                if is_sat:
                    sat_set.add((lane.id, area))
                    moves.append(_move(lane, area, "lane saturated", why, stats))
                    continue
                st["saturated"] = sorted([list(x) for x in sat_set])
                st["current"] = {"lane": lane.id, "area": area}
                store.save_state(st)
                return {"lane": lane, "area": area, "moves": moves}
        if worked:
            st["saturated"] = sorted([list(x) for x in sat_set])
            store.save_state(st)
            return {"lane": None, "area": None, "moves": moves}
        # Every lane-area is hunted out. Widen the circle and try again (local lanes only gain from this).
        old = st.get("radius_mi", profile.radius_mi)
        new = min(round(old * RADIUS_STEP, 1), RADIUS_CAP)
        if new == old:
            break
        st["radius_mi"] = new
        sat_set = {x for x in sat_set if x[1].startswith("metro:")}
        moves.append({"ts": _now(), "lane": "*", "area": "*", "decision": "widen radius",
                      "reason": f"every lane is hunted out at {old} mi, so the search circle grows to {new} mi",
                      "numbers": {}})
        st["saturated"] = sorted([list(x) for x in sat_set])
        store.save_state(st)  # pass ids carry the radius, so the next round sees fresh queries
    st["saturated"] = sorted([list(x) for x in sat_set])
    moves.append({"ts": _now(), "lane": "*", "area": "*", "decision": "hunted out",
                  "reason": f"every lane is hunted out at the widest radius ({RADIUS_CAP} mi); add lanes or a national lane",
                  "numbers": {}})
    store.save_state(st)
    return {"lane": None, "area": None, "moves": moves}


COVER_SHARE = 0.5  # an area whose center sits within half the radius of a hunted area adds little new ground


def covered_by(lane, area, runs, radius_mi):
    """(other_area, miles, radius) when a local area's circle sits inside one this lane already hunted."""
    if area.startswith(("metro:", "@")):
        return None
    hunted = {}  # other area -> the widest radius it was actually hunted at (from its pass ids, "...|r30.0")
    for r in runs:
        a = r.get("area")
        if r.get("lane") != lane.id or not a or a == area or a.startswith("metro:"):
            continue
        # Only a pass that ran and returned counts as hunted ground: an errored pass (Overpass timeout) found
        # nothing, and a Maps (gosom) pass is text based, so neither makes a neighbour a duplicate.
        if r.get("status", "ok") != "ok" or not is_osm_pass(r.get("pass", "")):
            continue
        m = re.search(r"\|r([\d.]+)$", r.get("pass", ""))
        if m:
            hunted[a] = max(hunted.get(a, 0.0), float(m.group(1)))
    if not hunted:
        return None
    try:
        me = geo.circle(area, radius_mi)
        for other, done_r in hunted.items():
            if done_r < radius_mi:
                continue  # hunted only at a smaller circle: it does not cover this one
            o = geo.circle(other, radius_mi)
            d = geo.miles_between((me["lat"], me["lng"]), (o["lat"], o["lng"]))
            if d < COVER_SHARE * radius_mi:
                return other, round(d, 1), done_r
    except Exception:
        return None  # a failed lookup never blocks a hunt
    return None


def _move(lane, area, decision, why, stats):
    nums = {k: stats[k] for k in ("runs", "found", "new", "dupes", "new_rate", "dupe_rate", "cost_per_new")}
    return {"ts": _now(), "lane": lane.id, "area": area, "decision": decision,
            "reason": f"{why}: new-unique {stats['new_rate']:.0%} (floor {lane.saturation['min_new_unique_rate']:.0%}), "
                      f"duplicates {stats['dupe_rate']:.0%} (ceiling {lane.saturation['max_dupe_rate']:.0%}), "
                      f"{stats['found']} found, {stats['new']} new over {stats['runs']} run(s)",
            "numbers": nums}


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")
