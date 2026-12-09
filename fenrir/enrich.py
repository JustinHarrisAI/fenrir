"""Free enrichment: read each lead's homepage and contact page for email addresses.

Person addresses go in `email`, generic inboxes in `generic_email`; never-reply roles are dropped (R15).
Nothing is verified here. An address is only "verified" when a verifier the business has a key for
says so (see verify.py), and unverified addresses are never exported as verified (R16).
"""
from __future__ import annotations

import re
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

from .filters import EMAIL, clean_emails, digits, domain
from .sitescore import fetch
from . import verify

CONTACT = re.compile(r'(?i)href=["\']([^"\']*(contact|about|team|staff|people)[^"\']*)["\']')


TEL = re.compile(r'(?i)href=["\']tel:([^"\']+)["\']')
US_PHONE = re.compile(r"(?<!\d)(?:\+?1[\s.-]?)?\(?([2-9]\d{2})\)?[\s.-]?(\d{3})[\s.-](\d{4})(?!\d)")


def emails_for(url: str) -> dict:
    """Addresses and listed phone numbers from the homepage and up to two contact pages.

    dead=True when the site's domain does not resolve: the website on the lead is wrong."""
    import socket
    import urllib.error
    found, phones = set(), []
    try:
        final, html = fetch(url)
    except urllib.error.URLError as e:
        dead = isinstance(getattr(e, "reason", None), socket.gaierror)
        return {"person": [], "generic": [], "phones": [], "dead": dead}
    except Exception:
        return {"person": [], "generic": [], "phones": [], "dead": False}
    pages = [html]
    for href, _ in CONTACT.findall(html)[:2]:
        try:
            pages.append(fetch(urllib.parse.urljoin(final, href))[1])
        except Exception:
            continue
    from collections import Counter
    shown = Counter()
    for page in pages:
        found |= set(EMAIL.findall(page.replace("&#64;", "@").replace("[at]", "@")))
        for t in TEL.findall(page):
            d = digits(urllib.parse.unquote(t))
            if d and d not in phones:
                phones.append(d)
        text = re.sub(r"(?is)<(script|style)\b.*?</\1>|<[^>]+>", " ", page)
        shown.update("".join(m) for m in US_PHONE.findall(text))
    phones += [d for d, _ in shown.most_common() if d not in phones]  # tel: links first, then by how often shown
    return dict(clean_emails(found, domain(final)), phones=phones, dead=False)


def correct(ld: dict, got: dict) -> None:
    """Site facts beat map facts: clear a dead website, take the site's own phone when the map's is not on it."""
    if got.get("dead"):
        ld["website_rejected"], ld["website"] = ld["website"], ""
    site = got.get("phones") or []
    if site and digits(ld.get("phone", "")) not in site:
        if ld.get("phone"):
            ld["phone_map"] = ld["phone"]
        ld["phone"], ld["phone_source"] = site[0], "website"


def run(store, limit=200, workers=8, deadline=None) -> dict:
    """Crawl un-enriched leads with a website and run the free check on every unchecked address.

    With `deadline` (epoch seconds) no new site is started after it; sites already started finish."""
    import time
    from concurrent.futures import FIRST_COMPLETED, wait

    todo = [ld for ld in store.leads()
            if (ld.get("website") and not ld.get("enriched"))
            or (ld.get("email") and not ld.get("email_status"))
            or (ld.get("generic_email") and not ld.get("generic_status"))][:limit]

    def one(ld):
        if ld.get("website") and not ld.get("enriched"):
            got = emails_for(ld["website"])
            ld["email"] = ld.get("email") or (got["person"] or [""])[0]
            ld["generic_email"] = ld.get("generic_email") or (got["generic"] or [""])[0]
            correct(ld, got)
            ld["enriched"] = True
        verify.apply(ld)
        store.update(ld)
        return ld

    done = []
    with ThreadPoolExecutor(workers) as ex:
        queue, running = list(todo), set()
        while queue or running:
            while queue and len(running) < workers and (deadline is None or time.time() < deadline):
                running.add(ex.submit(one, queue.pop(0)))
            if not running:
                break
            fin, running = wait(running, return_when=FIRST_COMPLETED)
            done += [f.result() for f in fin if not f.exception()]
    files = store.flush()
    return {"checked": len(done), "with_email": sum(1 for ld in done if ld.get("email") or ld.get("generic_email")),
            "mx_ok": sum(1 for ld in done if "mx_ok" in (ld.get("email_status"), ld.get("generic_status"))),
            "files": files}
