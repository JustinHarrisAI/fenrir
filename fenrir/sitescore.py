"""Quick website readiness score, homepage only, 0 to 100. Higher means more is already in place.

Used by lanes with a teardown_filter (keep only weak sites). No website scores 0.
The full multi-page teardown lives in tools/teardown.py; this is the cheap nightly pass.
"""
from __future__ import annotations

import datetime as dt
import re
import urllib.request

UA = "Mozilla/5.0 (compatible; fenrir-hunt/0.1)"
CHECKS = [
    ("https", 15, lambda u, h: u.startswith("https://")),
    ("mobile viewport", 15, lambda u, h: re.search(r'(?i)<meta[^>]+name=["\']viewport', h)),
    ("online booking", 15, lambda u, h: re.search(r"(?i)calendly|acuityscheduling|squareup\.com/appointments|vagaro|booksy|setmore|housecallpro|jobber|servicetitan|book (now|online)|schedule (now|online)", h)),
    ("chat widget", 10, lambda u, h: re.search(r"(?i)intercom|drift\.com|tawk\.to|livechat|crisp\.chat|tidio|hubspot.*conversations|podium|birdeye", h)),
    ("contact form", 10, lambda u, h: re.search(r"(?is)<form\b.*?(email|phone|message)", h)),
    ("structured data", 10, lambda u, h: re.search(r"(?i)application/ld\+json", h)),
    ("fresh copyright", 10, lambda u, h: any(int(y) >= dt.date.today().year - 1 for y in re.findall(r"(?:©|&copy;|copyright)\s*(?:\d{4}\s*[-–]\s*)?(20\d\d)", h, re.I))),
    ("analytics", 5, lambda u, h: re.search(r"(?i)gtag\(|googletagmanager|plausible|fathom|segment\.com", h)),
    ("meta description", 10, lambda u, h: re.search(r'(?i)<meta[^>]+name=["\']description', h)),
]


def fetch(url: str, timeout=15) -> tuple[str, str]:
    u = url if "://" in url else "https://" + url
    req = urllib.request.Request(u, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.geturl(), r.read(600_000).decode("utf-8", "replace")


def score(url: str) -> dict:
    if not url:
        return {"score": 0, "why": "no website"}
    try:
        final, html = fetch(url)
    except Exception as e:
        return {"score": 0, "why": f"site did not load ({type(e).__name__})"}
    got = [(n, w) for n, w, f in CHECKS if f(final, html)]
    missing = [n for n, w, f in CHECKS if (n, w) not in got]
    return {"score": sum(w for _, w in got), "why": "missing: " + (", ".join(missing) or "nothing"), "html": html, "url": final}
