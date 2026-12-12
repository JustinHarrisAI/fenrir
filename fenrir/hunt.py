"""One hunt run for one business: ask the strategist where to hunt, query every enabled source,
filter (lane excludes, suppression, R15 role addresses, optional site-score filter), dedupe against
everything this business already holds, store, log the numbers, repeat until the run budget is spent.
"""
from __future__ import annotations

import os
import time
import uuid

from . import geo, sitescore, sources, strategist
from .filters import clean_emails, domain, generic_name, keys, suppressed


def passes(lane, radius, srcs) -> list:
    """Pass ids for a lane: one tag pass per tag source, one pass per search term per term source."""
    out = []
    for s in srcs:
        if s.NAME in ("osm", "fixture") and lane.osm:
            out.append(f"{s.NAME}|*|r{radius}")
        if s.NAME != "osm":
            out += [f"{s.NAME}|{t}|r{radius}" for t in lane.terms]
    return out


def circle_for(area, radius, state):
    if area.startswith("metro:"):
        cbsa = area.split(":", 1)[1]
        for ranked in state.get("metro_rank", {}).values():
            for m in ranked:
                if m["cbsa"] == cbsa:
                    return {"name": m["name"], "lat": m["lat"], "lng": m["lng"], "radius_m": int(m["radius_mi"] * 1609.34)}
        raise LookupError(area)
    return geo.circle(area, radius)


FLUSH_EVERY = 60  # seconds between lead-book writes during a hunt


def run(profile, store, max_seconds=None, max_passes=None, log=print) -> dict:
    max_seconds = max_seconds or int(os.environ.get("FENRIR_RUN_SECONDS", "1800"))
    max_passes = max_passes or int(os.environ.get("FENRIR_MAX_PASSES", "40"))
    # Paid sources run only when the profile gives this business a per-run budget above zero.
    srcs = [s for s in sources.enabled() if s.NAME != "apify" or profile.budget_per_run_usd > 0]
    if not srcs:
        raise RuntimeError("no lead source is enabled (OSM is free and on by default; check FENRIR_OFFLINE)")
    st = store.state()
    if profile.home and "home_point" not in st:
        c = geo.circle(profile.home, 1)
        st["home_point"] = [c["lat"], c["lng"]]
        store.save_state(st)
    run_id, t0 = uuid.uuid4().hex[:12], time.time()
    last_flush = 0.0  # the first new leads are written at once
    total = {"run_id": run_id, "business": profile.business, "passes": 0, "found": 0, "new": 0, "dupes": 0,
             "dropped": 0, "cost_usd": 0.0, "moves": [], "lanes": {}}

    worked = set()

    def radius():
        return store.state().get("radius_mi", profile.radius_mi)

    while total["passes"] < max_passes and time.time() - t0 < max_seconds:
        tgt = strategist.next_target(profile, store, lambda ln, ar: passes(ln, radius(), srcs), worked)
        total["moves"] += tgt["moves"]
        for m in tgt["moves"]:
            log(f"MOVE {m['lane']} {m['area']}: {m['decision']}: {m['reason']}")
        lane, area = tgt["lane"], tgt["area"]
        if lane is None:
            break
        worked.add((lane.id, area))
        st = store.state()
        done = strategist.lane_stats(store.runs(), lane.id, area, 10**6)["passes_done"]
        todo = [p for p in passes(lane, radius(), srcs) if p not in done]
        if strategist.covered_by(lane, area, store.runs(), radius()):  # overlap holds for OSM only, never Maps
            todo = [p for p in todo if not strategist.is_osm_pass(p)]
        log(f"LANE {lane.id} in {area}: {len(todo)} queries to run")
        c = circle_for(area, radius(), st)
        for p in todo:
            if total["passes"] >= max_passes or time.time() - t0 >= max_seconds:
                break
            src_name, term, _r = p.split("|")
            src = next(s for s in srcs if s.NAME == src_name)
            row = {"run_id": run_id, "lane": lane.id, "area": area, "pass": p, "source": src_name,
                   "term": None if term == "*" else term, "found": 0, "new": 0, "dupes": 0, "dropped": 0,
                   "cost_usd": 0.0, "status": "ok"}
            try:
                found = src.search(lane, row["term"], c)
            except Exception as e:  # one bad source never stops the night
                row.update(status="error", error=f"{type(e).__name__}: {e}"[:300])
                total["errors"] = total.get("errors", 0) + 1
                total.setdefault("error_samples", []).append(f"{src_name}: {row['error']}"[:200])
                store.log_run(row)
                log(f"ERR  {lane.id} {area} {p}: {row['error']}")
                total["passes"] += 1
                continue
            keep, seen_batch = [], set()
            for ld in found:
                try:
                    ld.update(lane=lane.id, fit_tag=lane.fit_tag, audience=lane.audience, area=area,
                              found_at=time.strftime("%Y-%m-%d"))
                    em = clean_emails([ld.get("email", "")] if ld.get("email") else [], domain(ld.get("website", "")))
                    ld["email"] = (em["person"] or [""])[0]
                    ld["generic_email"] = (em["generic"] or [""])[0]
                    bad = generic_name(ld.get("name", "")) or lane.excluded(ld["name"]) or suppressed(ld, profile.suppress_domains)
                except Exception as e:  # one malformed row never stops the pass; it is counted as dropped
                    log(f"DROP {lane.id} {area}: bad row ({type(e).__name__})")
                    bad = True
                if bad:
                    row["dropped"] += 1
                    continue
                keep.append(ld)
            row["found"] = len(keep)
            fresh = []
            for ld in keep:
                ks = keys(ld)
                if store.known(ks) or seen_batch & set(ks):
                    row["dupes"] += 1
                    continue
                seen_batch.update(ks)
                fresh.append(ld)
            if lane.require_website:  # no website means sitescore 0, which would flood the queue
                sited = [ld for ld in fresh if domain(ld.get("website", ""))]
                row["dropped"] += len(fresh) - len(sited)
                fresh = sited
            if lane.teardown_filter and os.environ.get("FENRIR_SITESCORE", "1") != "0":
                cap = lane.max_score
                weak = []
                for ld in fresh:
                    sc = sitescore.score(ld.get("website", "")) if not os.environ.get("FENRIR_FIXTURES") else {"score": ld.get("teardown_score", 0)}
                    ld["teardown_score"] = sc["score"]
                    (weak if sc["score"] <= cap else []).append(ld)
                row["dropped"] += len(fresh) - len(weak)
                fresh = weak
            row["new"] = store.add(fresh)
            store.log_run(row)
            if row["new"] and time.time() - last_flush >= FLUSH_EVERY:  # leads on disk early, not only at the end
                store.flush()
                last_flush = time.time()
            log(f"HUNT {lane.id} {area} {p}: found {row['found']} new {row['new']} dupes {row['dupes']} dropped {row['dropped']}")
            for k in ("found", "new", "dupes", "dropped"):
                total[k] += row[k]
            ln = total["lanes"].setdefault(f"{lane.id}@{area}", {"found": 0, "new": 0, "dupes": 0})
            for k in ("found", "new", "dupes"):
                ln[k] += row[k]
            total["passes"] += 1
    st = store.state()
    st.setdefault("moves", []).extend(total["moves"])
    st["moves"] = st["moves"][-200:]
    st["last_run"] = {k: total[k] for k in ("run_id", "passes", "found", "new", "dupes", "dropped")}
    store.save_state(st)
    total["seconds"] = round(time.time() - t0)
    total["files"] = store.flush()
    return total
