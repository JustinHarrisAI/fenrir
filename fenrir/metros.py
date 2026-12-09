"""Size every US metro from public data and rank by fit density.

Source: Census County Business Patterns, metro file (no key), and the Census CBSA gazetteer for names,
centre points and land area. Fit establishments = establishments in the lane's NAICS codes, minus those
under 5 staff when the size class is published. Fit density = fit establishments per 100 square miles.
A metro needs at least MIN_FIT fit establishments to be ranked, so tiny dense towns do not win.
"""
from __future__ import annotations

import csv
import io
import math
import os
import urllib.request
import zipfile
from pathlib import Path

CBP = [("2023", "https://www2.census.gov/programs-surveys/cbp/datasets/2023/cbp23msa.zip"),
       ("2022", "https://www2.census.gov/programs-surveys/cbp/datasets/2022/cbp22msa.zip")]
GAZ = "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2023_Gazetteer/2023_Gaz_cbsa_national.zip"
MIN_FIT = int(os.environ.get("FENRIR_METRO_MIN_FIT", "100"))
CACHE = Path(os.environ.get("FENRIR_CACHE", Path.home() / ".cache" / "fenrir"))


def _zip_text(url: str, name: str) -> str:
    CACHE.mkdir(parents=True, exist_ok=True)
    p = CACHE / name
    if not p.exists():
        tmp = p.with_suffix(".part")
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "fenrir-hunt"}), timeout=300) as r:
            tmp.write_bytes(r.read())
        tmp.rename(p)
    with zipfile.ZipFile(p) as z:
        inner = next(n for n in z.namelist() if n.lower().endswith((".txt", ".csv")))
        return z.read(inner).decode("latin-1")


def gazetteer(text: str | None = None) -> dict:
    if text is None and os.environ.get("FENRIR_GAZ_FILE"):
        text = Path(os.environ["FENRIR_GAZ_FILE"]).read_text()
    text = text if text is not None else _zip_text(GAZ, "gaz_cbsa.zip")
    out = {}
    rows = csv.DictReader(io.StringIO(text), delimiter="\t")
    rows.fieldnames = [f.strip() for f in rows.fieldnames]
    for r in rows:
        if "Metro" not in (r.get("CBSA_TYPE") or r.get("NAME", "")):
            if "Metro Area" not in r.get("NAME", ""):
                continue
        out[r["GEOID"].strip()] = {
            "cbsa": r["GEOID"].strip(), "name": r["NAME"].strip(),
            "lat": float(r["INTPTLAT"]), "lng": float(r["INTPTLONG"].strip()),
            "sqmi": float(r["ALAND_SQMI"]),
        }
    return out


def fit_counts(naics: list, text: str | None = None) -> tuple[dict, str]:
    year = ""
    if text is None and os.environ.get("FENRIR_CBP_FILE"):
        text, year = Path(os.environ["FENRIR_CBP_FILE"]).read_text(), "fixture"
    if text is None:
        for y, url in CBP:
            try:
                text, year = _zip_text(url, f"cbp{y}msa.zip"), y
                break
            except Exception:
                continue
        if text is None:
            raise RuntimeError("County Business Patterns download failed for every year")
    want = {n.strip() for n in naics}
    out = {}
    rows = csv.DictReader(io.StringIO(text))
    rows.fieldnames = [f.strip().strip('"').lower() for f in rows.fieldnames]
    for r in rows:
        code = r["naics"].replace("/", "").replace("-", "").strip()
        if code not in want:
            continue
        try:
            est = int(r["est"])
        except (TypeError, ValueError):
            continue
        try:
            tiny = int(r.get("n<5") or "x")
        except ValueError:
            tiny = 0
        out[r["msa"].strip()] = out.get(r["msa"].strip(), 0) + max(est - tiny, 0)
    return out, year


def rank(naics: list, exclude=(), cbp_text=None, gaz_text=None) -> list:
    """Metros best first: [{'cbsa','name','lat','lng','radius_mi','fit','density','rank'}]."""
    gaz = gazetteer(gaz_text)
    counts, year = fit_counts(naics, cbp_text)
    ranked = []
    for cbsa, fit in counts.items():
        g = gaz.get(cbsa)
        if not g or fit < MIN_FIT or cbsa in exclude:
            continue
        ranked.append(dict(g, fit=fit, density=round(fit / max(g["sqmi"], 1) * 100, 2), year=year,
                           radius_mi=round(min(max(math.sqrt(g["sqmi"] / math.pi), 10), 40), 1)))
    ranked.sort(key=lambda m: (-m["density"], -m["fit"]))
    for i, m in enumerate(ranked, 1):
        m["rank"] = i
    return ranked


def principal_city(metro_name: str) -> str:
    """'Phoenix-Mesa-Chandler, AZ Metro Area' -> 'Phoenix, AZ'."""
    head, _, rest = metro_name.partition(",")
    state = rest.replace("Metro Area", "").strip().split("-")[0].strip()
    return f"{head.split('-')[0].strip()}, {state}"
