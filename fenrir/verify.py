"""Free email checks: well-formed address, not a throwaway domain, and the domain accepts mail (MX record).

This is a domain check, not a mailbox check: it proves the address can receive mail at that domain, not that
the mailbox exists. Statuses: mx_ok, no_mx, disposable, bad_syntax, unchecked (lookup failed). Mailbox-level
verification needs a paid verifier; plug yours in with FENRIR_VERIFIER_MODULE (a module with check(email)).
DNS goes over HTTPS to a public resolver, so it works where port 53 or 25 is blocked. No key.
"""
from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from functools import lru_cache
from pathlib import Path

from .filters import EMAIL

# Vendored copy of the community list (CC0): github.com/disposable-email-domains/disposable-email-domains,
# refreshed by hand with the `curl` line in references/disposable-domains.md. A few extras stay inline.
_EXTRA = {"mailinator.com", "guerrillamail.com", "10minutemail.com", "tempmail.com", "yopmail.com",
          "trashmail.com", "sharklasers.com", "getnada.com", "dispostable.com", "maildrop.cc"}


def _load() -> frozenset:
    f = Path(__file__).parent / "data" / "disposable_domains.txt"
    names = {x.strip().lower() for x in f.read_text().splitlines()} if f.exists() else set()
    return frozenset(names | _EXTRA)


DISPOSABLE = _load()


def is_disposable(dom: str) -> bool:
    """True for a listed domain or any subdomain of one (mail.example-trash.com when example-trash.com is listed)."""
    parts = dom.lower().strip(".").split(".")
    return any(".".join(parts[i:]) in DISPOSABLE for i in range(len(parts) - 1))


RESOLVERS = ["https://cloudflare-dns.com/dns-query", "https://dns.google/resolve"]


@lru_cache(maxsize=4096)
def mx(domain: str) -> bool | None:
    """True if the domain has MX (or, per RFC 5321, an A record fallback); None if no resolver answered."""
    if os.environ.get("FENRIR_OFFLINE"):
        return not domain.endswith(".invalid")
    for rtype in ("MX", "A"):
        ans = None
        for base in RESOLVERS:
            try:
                req = urllib.request.Request(f"{base}?{urllib.parse.urlencode({'name': domain, 'type': rtype})}",
                                             headers={"Accept": "application/dns-json"})
                with urllib.request.urlopen(req, timeout=4) as r:
                    ans = json.load(r)
                break
            except Exception:
                continue
        if ans is None:
            return None
        if ans.get("Status") == 3:  # NXDOMAIN
            return False
        if any(a.get("type") in (15, 1) for a in ans.get("Answer", [])):
            return True
    return False


def check(email: str) -> str:
    plug = os.environ.get("FENRIR_VERIFIER_MODULE")
    if plug:
        from importlib import import_module
        return import_module(plug).check(email)
    e = (email or "").strip().lower()
    if not EMAIL.fullmatch(e):
        return "bad_syntax"
    dom = e.split("@", 1)[1]
    if is_disposable(dom):
        return "disposable"
    ok = mx(dom)
    return "unchecked" if ok is None else ("mx_ok" if ok else "no_mx")


def apply(ld: dict) -> dict:
    """Set email_status (person address) and generic_status; clear an address whose domain takes no mail."""
    for field, status in (("email", "email_status"), ("generic_email", "generic_status")):
        if ld.get(field):
            st = check(ld[field])
            ld[status] = st
            if st in ("no_mx", "bad_syntax", "disposable"):
                ld[f"{field}_rejected"] = ld[field]
                ld[field] = ""
    return ld
