"""Rules that always run, whatever the install: suppression and role addresses (R15), dedupe keys."""
from __future__ import annotations

import re
from urllib.parse import urlparse

# Role prefixes that never buy or never reply (R15). Generic inboxes such as info@ are kept as a
# company line but never as a person's address.
NEVER = {"jobs", "careers", "career", "hr", "recruiting", "noreply", "no-reply", "donotreply", "do-not-reply",
         "billing", "invoices", "accounts-payable", "ap", "abuse", "postmaster", "webmaster", "privacy",
         "unsubscribe", "bounce", "mailer-daemon", "legal", "press", "media"}
GENERIC = {"info", "hello", "contact", "office", "admin", "sales", "support", "team", "mail", "inquiries",
           "enquiries", "frontdesk", "reception", "service", "help", "booking", "bookings", "events"}
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
FREEMAIL = {"gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "aol.com", "icloud.com", "msn.com", "live.com"}
JUNK_DOMAINS = {"facebook.com", "instagram.com", "yelp.com", "linktr.ee", "google.com", "business.site",
                "squarespace.com", "wixsite.com", "godaddysites.com", "sentry.io", "example.com"}


def domain(url: str) -> str:
    if not url:
        return ""
    u = url if "://" in url else "http://" + url
    host = (urlparse(u).hostname or "").lower()
    host = host[4:] if host.startswith("www.") else host
    return "" if any(host == j or host.endswith("." + j) for j in JUNK_DOMAINS) else host


def digits(phone: str) -> str:
    d = re.sub(r"\D", "", phone or "")
    return d[-10:] if len(d) >= 10 else ""


def name_key(name: str) -> str:
    n = re.sub(r"[^a-z0-9 ]", " ", (name or "").lower())
    n = re.sub(r"\b(llc|inc|pllc|pc|corp|co|ltd|the|and|of)\b", " ", n)
    return re.sub(r"\s+", " ", n).strip()


# Category words. A name made only of these ("Chiropractic", "Dental Office", "Law Firm") is a map label, not a
# business: OpenStreetMap carries many such unnamed-business tags. Place words are not here on purpose:
# "Las Vegas Dental" is a real practice name.
CATEGORY_WORDS = set("""
dental dentist dentists dentistry orthodontics orthodontist family cosmetic general medical medicine clinic clinics center
centre office offices law lawyer lawyers attorney attorneys legal firm group practice chiropractic chiropractor
health care healthcare services service associates marketing agency advertising digital media architecture architect
architects design cleaning commercial janitorial company studio spa med urgent pediatrics pediatric physical therapy
wellness surgery surgical plastic doctor doctors dr md dds physician physicians event events planning planner
planners management dmc venue catering pharmacy pharmacist injury accident personal
""".split())


def generic_name(name: str) -> bool:
    """True when a name has no word of its own beyond category words (or is empty)."""
    words = name_key(name).split()
    return not words or all(w in CATEGORY_WORDS for w in words)


def keys(lead: dict) -> list:
    """Every identity a lead can be matched on: place or source id, website domain, name plus phone."""
    out = []
    if lead.get("place_id"):
        out.append("pid:" + lead["place_id"])
    if lead.get("source_id"):
        out.append("sid:" + lead["source_id"])
    d = domain(lead.get("website", ""))
    if d:
        out.append("dom:" + d)
    nk, ph = name_key(lead.get("name", "")), digits(lead.get("phone", ""))
    if nk and ph:
        out.append(f"np:{nk}|{ph}")
    return out


def classify_email(addr: str) -> str:
    """'person', 'generic' or 'never'."""
    local = addr.split("@", 1)[0].lower()
    base = re.split(r"[._+-]", local)[0]
    if local in NEVER or base in NEVER:
        return "never"
    if local in GENERIC or base in GENERIC:
        return "generic"
    return "person"


def clean_emails(found, site_domain: str = "") -> dict:
    """Split found addresses into person and generic lists, dropping never-reply ones and other-site junk."""
    person, generic = [], []
    # Sources hand over raw text: OpenStreetMap packs several addresses into one tag ("a@x.com;b@x.com"),
    # adds "mailto:", or holds no address at all. Keep only well-formed addresses.
    parts = {p.lower().strip(" .<>\"'").removeprefix("mailto:") for e in found for p in re.split(r"[;,\s]+", e or "")}
    for a in sorted(x for x in parts if EMAIL.fullmatch(x)):
        dom = a.split("@", 1)[1]
        if dom in JUNK_DOMAINS or a.endswith((".png", ".jpg", ".gif", ".webp", ".svg")):
            continue
        if site_domain and dom != site_domain and dom not in FREEMAIL:
            continue
        kind = classify_email(a)
        if kind == "person":
            person.append(a)
        elif kind == "generic":
            generic.append(a)
    return {"person": person, "generic": generic}


def suppressed(lead: dict, suppress_domains, suppress_emails=()) -> str:
    """Reason string if the lead must not be kept, else ''."""
    d = domain(lead.get("website", ""))
    for s in suppress_domains:
        if d and (d == s or d.endswith("." + s)):
            return f"suppressed domain {s}"
    e = (lead.get("email") or "").lower()
    if e and e in suppress_emails:
        return "suppressed email"
    if e and classify_email(e) == "never":
        return "role address"
    return ""
