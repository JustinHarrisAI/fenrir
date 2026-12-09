"""fenrir onboard | hunt | enrich | plan | export

  fenrir onboard --out business-profile.yaml      write a profile by answering a few questions
  fenrir hunt --profile business-profile.yaml     one hunt run; leads land in ./fenrir-out/<business>/
  fenrir enrich --profile ...                     read lead websites for email addresses (free)
  fenrir plan --profile ... [--write plan.md]     the strategist's state, moves and metro ranking
  fenrir export --profile ... --format csv|json   print the lead book
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from . import __version__, enrich, hunt, plan
from . import profile as prof
from .store import FileStore

PRESETS = {
    # A starting point per common business type; the onboarding writes these as editable lanes.
    "agency": [("law firms", ["law firm", "attorney"], [{"office": "lawyer"}]),
               ("accounting firms", ["CPA firm", "accounting firm"], [{"office": "accountant"}]),
               ("dental practices", ["dentist", "dental office"], [{"amenity": "dentist"}])],
    "home-services": [("property managers", ["property management company"], [{"office": "property_management"}]),
                      ("real estate offices", ["real estate agency"], [{"office": "estate_agent"}])],
}


def store_for(p, args):
    mod = os.environ.get("FENRIR_STORE_MODULE")  # plug in your own store: a module with Store(business)
    if mod:
        from importlib import import_module
        return import_module(mod).Store(p.business)
    return FileStore(args.out_dir, p.business)


def cmd_onboard(a):
    if a.from_profile:  # start from a sample or an existing profile: validate, then copy
        p = prof.load(a.from_profile)
        import shutil
        shutil.copyfile(a.from_profile, a.out)
        print(f"wrote {a.out}: {len(p.lanes)} lanes for {p.business} around {p.home}. Next: fenrir hunt --profile {a.out}")
        return
    ask = (lambda q, d="": input(f"{q}{f' [{d}]' if d else ''}: ").strip() or d) if not a.yes else (lambda q, d="": d)
    business = a.business or ask("Business slug (lowercase, dashes)", "my-business")
    home = a.home or ask("Home city", "Austin, TX")
    radius = float(a.radius or ask("Search radius in miles", "25"))
    preset = a.preset or ask(f"Who do you sell to? ({', '.join(PRESETS)}, or custom)", "agency")
    if preset in PRESETS:
        rows = PRESETS[preset]
    else:
        what = ask("Describe one kind of buyer, e.g. 'dental practices'", "dental practices")
        rows = [(what, [what], [])]
    lanes = []
    for i, (label, terms, osm) in enumerate(rows, 1):
        lanes.append({"id": label.replace(" ", "_"), "priority": i, "scope": "local", "why": f"Onboarding preset {preset}",
                      "terms": terms, "osm": osm, "areas": [home], "fit_tag": label.replace(" ", "_"),
                      "audience": "buyer", "titles": ["Owner", "Founder", "President", "Managing Partner"],
                      "exclude_name_regex": "", "saturation": dict(prof.DEFAULT_SATURATION)})
    suppress = [d.strip() for d in (a.suppress or "").split(",") if d.strip()]
    path = prof.write(a.out, business, home, radius, lanes, suppress)
    print(f"wrote {path}: {len(lanes)} lanes around {home}. Edit it freely, then run: fenrir hunt --profile {path}")


def cmd_hunt(a):
    p = prof.load(a.profile)
    st = store_for(p, a)
    res = hunt.run(p, st, max_seconds=a.seconds, max_passes=a.passes, log=(lambda *_: None) if a.quiet else print)
    print(json.dumps({k: v for k, v in res.items() if k != "moves"} | {"moves": len(res["moves"])}, indent=1))
    if res["passes"] and res.get("errors", 0) == res["passes"]:
        print(f"every query failed ({res['errors']}); first errors: {res['error_samples'][:3]}", file=sys.stderr)
        return 2  # nothing was searched: a scheduler or CI should retry, not report an empty success
    return 0 if res["passes"] else 1


def cmd_enrich(a):
    p = prof.load(a.profile)
    print(json.dumps(enrich.run(store_for(p, a), limit=a.limit), indent=1))


def cmd_plan(a):
    p = prof.load(a.profile)
    md = plan.render(p, store_for(p, a))
    if a.write:
        open(a.write, "w").write(md)
        print(f"wrote {a.write}")
    else:
        print(md)


def cmd_export(a):
    p = prof.load(a.profile)
    rows = store_for(p, a).leads()
    if a.format == "json":
        json.dump(rows, sys.stdout, indent=1)
        return
    import csv
    from .store import COLUMNS
    w = csv.DictWriter(sys.stdout, fieldnames=COLUMNS, extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)


def cmd_demo(a):
    """Two simulated nights on the bundled sample data: no keys, no network, about a second.

    Shows what one live run cannot: a lane hunted out, logged with its numbers, and the hunt moving on."""
    from pathlib import Path
    fx = Path(__file__).resolve().parent.parent / "tests" / "fixtures"
    if not fx.is_dir():
        print("demo needs the sample data in tests/fixtures: run it from a clone of the repository")
        return 1
    os.environ.update(FENRIR_OFFLINE="1", FENRIR_OSM="0", FENRIR_GOSOM="0", FENRIR_FIXTURES=str(fx),
                      FENRIR_CBP_FILE=str(fx / "cbp_mini.csv"), FENRIR_GAZ_FILE=str(fx / "gaz_mini.txt"))
    p = prof.load(fx.parent.parent / "profiles" / "dental-agency.yaml")
    st = FileStore(a.out_dir, p.business + "-demo")
    for night, cap in ((1, 6), (2, 50)):
        res = hunt.run(p, st, max_passes=cap, log=lambda *_: None)
        print(f"night {night}: {res['passes']} queries, {res['found']} found, {res['new']} new, {res['dupes']} duplicates")
        for key, n in res["lanes"].items():
            lane, area = key.split("@", 1)
            print(f"  HUNT {lane} in {plan._area(st.state(), area)}: {n['found']} found, {n['new']} new")
        for m in res["moves"]:
            print(f"  MOVE {m['lane']} {m['area']}: {m['decision']}: {m['reason']}")
    out = Path(st.dir) / "plan.md"
    out.write_text(plan.render(p, st))
    print(f"lead book {st.flush()['csv']}, plan {out}. Sample data only: run `fenrir hunt` for real leads.")
    return 0


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)  # progress shows as it happens, even through a pipe
    ap = argparse.ArgumentParser(prog="fenrir", description="Lead hunter that never stalls.")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    o = sub.add_parser("onboard")
    o.add_argument("--out", default="business-profile.yaml")
    for f in ("business", "home", "radius", "preset", "suppress"):
        o.add_argument(f"--{f}")
    o.add_argument("--yes", action="store_true", help="take defaults, ask nothing")
    o.add_argument("--from", dest="from_profile", help="start from a sample profile, e.g. profiles/dental-agency.yaml")
    sub.add_parser("demo", help="two simulated nights on sample data: see saturation and lane moves, no keys").add_argument(
        "--out-dir", default=os.environ.get("FENRIR_OUT", "fenrir-out"))
    for name in ("hunt", "enrich", "plan", "export"):
        s = sub.add_parser(name)
        s.add_argument("--profile", default="business-profile.yaml")
        s.add_argument("--out-dir", default=os.environ.get("FENRIR_OUT", "fenrir-out"))
        if name == "hunt":
            s.add_argument("--seconds", type=int)
            s.add_argument("--passes", type=int)
            s.add_argument("--quiet", action="store_true")
        if name == "enrich":
            s.add_argument("--limit", type=int, default=200)
        if name == "plan":
            s.add_argument("--write")
        if name == "export":
            s.add_argument("--format", choices=["csv", "json"], default="csv")
    a = ap.parse_args(argv)
    return {"onboard": cmd_onboard, "demo": cmd_demo, "hunt": cmd_hunt, "enrich": cmd_enrich, "plan": cmd_plan, "export": cmd_export}[a.cmd](a) or 0


if __name__ == "__main__":
    sys.exit(main())
