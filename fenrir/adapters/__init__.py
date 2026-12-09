"""Optional CRM and sending-tool adapters. Every one is OFF unless its key AND its enable flag are set.

Fenrir never sends email and never puts a cold lead in a CRM. An adapter only pushes rows the
business has marked warm (warm=true in the lead book), and only when FENRIR_<TOOL>_ENABLE=1.
"""
from __future__ import annotations

import json
import os
import urllib.request

ADAPTERS = {
    "highlevel": {"key": "HIGHLEVEL_API_KEY", "url": "https://services.leadconnectorhq.com/contacts/upsert", "extra": "HIGHLEVEL_LOCATION_ID"},
    "hubspot": {"key": "HUBSPOT_TOKEN", "url": "https://api.hubapi.com/crm/v3/objects/companies", "extra": None},
    "instantly": {"key": "INSTANTLY_API_KEY", "url": "https://api.instantly.ai/api/v2/leads", "extra": "INSTANTLY_CAMPAIGN_ID"},
    "smartlead": {"key": "SMARTLEAD_API_KEY", "url": "https://server.smartlead.ai/api/v1/campaigns/{campaign}/leads", "extra": "SMARTLEAD_CAMPAIGN_ID"},
}


def configured(name: str) -> bool:
    a = ADAPTERS[name]
    return bool(os.environ.get(a["key"])) and os.environ.get(f"FENRIR_{name.upper()}_ENABLE") == "1" and \
        (a["extra"] is None or bool(os.environ.get(a["extra"])))


def body(name: str, ld: dict) -> dict:
    if name == "highlevel":
        return {"locationId": os.environ["HIGHLEVEL_LOCATION_ID"], "companyName": ld["name"], "email": ld.get("email") or None,
                "phone": ld.get("phone") or None, "website": ld.get("website") or None, "tags": [f"fenrir:{ld['fit_tag']}"], "source": "fenrir"}
    if name == "hubspot":
        return {"properties": {"name": ld["name"], "domain": ld.get("website", ""), "phone": ld.get("phone", ""), "city": ld.get("city", "")}}
    if name == "instantly":
        return {"campaign": os.environ["INSTANTLY_CAMPAIGN_ID"], "email": ld["email"], "company_name": ld["name"], "website": ld.get("website", "")}
    if name == "smartlead":
        return {"lead_list": [{"email": ld["email"], "company_name": ld["name"], "website": ld.get("website", "")}]}
    raise KeyError(name)


def push(name: str, leads: list, opener=urllib.request.urlopen) -> dict:
    """Push warm leads only. Returns counts. Does nothing unless configured(name)."""
    if not configured(name):
        return {"adapter": name, "pushed": 0, "skipped": len(leads), "reason": "not configured"}
    a, pushed, skipped = ADAPTERS[name], 0, 0
    url = a["url"].replace("{campaign}", os.environ.get("SMARTLEAD_CAMPAIGN_ID", ""))
    if name == "smartlead":
        url += f"?api_key={os.environ[a['key']]}"
    for ld in leads:
        if str(ld.get("warm", "")).lower() not in ("1", "true", "yes") or (name in ("instantly", "smartlead") and not ld.get("email")):
            skipped += 1
            continue
        req = urllib.request.Request(url, data=json.dumps(body(name, ld)).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "Version": "2021-07-28",
                                              **({} if name == "smartlead" else {"Authorization": f"Bearer {os.environ[a['key']]}"})})
        with opener(req, timeout=30):
            pushed += 1
    return {"adapter": name, "pushed": pushed, "skipped": skipped}
