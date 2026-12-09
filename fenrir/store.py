"""Where leads, run history and strategist state live. The core ships a file store (CSV and JSON).

Any other store (a database, a CRM staging table) implements the same five methods. One store holds
one business: a store never reads or writes another business's rows.
"""
from __future__ import annotations

import csv
import json
import time
from pathlib import Path

from .filters import keys

COLUMNS = ["name", "website", "email", "email_status", "generic_email", "generic_status", "phone", "phone_source", "address", "city", "region", "postcode",
           "lat", "lng", "category", "lane", "fit_tag", "audience", "area", "source", "source_id",
           "teardown_score", "found_at"]


class FileStore:
    def __init__(self, root: str | Path, business: str):
        self.dir = Path(root) / business
        self.dir.mkdir(parents=True, exist_ok=True)
        self.business = business
        self._leads = json.loads((self.dir / "leads.json").read_text()) if (self.dir / "leads.json").exists() else []
        self._index = {k for ld in self._leads for k in keys(ld)}

    # identity
    def known(self, ks) -> bool:
        return any(k in self._index for k in ks)

    def add(self, leads) -> int:
        n = 0
        for ld in leads:
            ks = keys(ld)
            if not ks or self.known(ks):
                continue
            self._index.update(ks)
            self._leads.append(ld)
            n += 1
        return n

    def update(self, lead) -> None:
        """Enrich writes back through here; the lead dict is already in the list."""

    def leads(self):
        return list(self._leads)

    # run history, for the strategist
    def runs(self):
        f = self.dir / "runs.jsonl"
        return [json.loads(x) for x in f.read_text().splitlines() if x.strip()] if f.exists() else []

    def log_run(self, row: dict) -> None:
        row = dict(row, ts=row.get("ts") or time.strftime("%Y-%m-%dT%H:%M:%S"))
        with (self.dir / "runs.jsonl").open("a") as f:
            f.write(json.dumps(row) + "\n")

    def state(self) -> dict:
        f = self.dir / "state.json"
        return json.loads(f.read_text()) if f.exists() else {}

    def save_state(self, st: dict) -> None:
        (self.dir / "state.json").write_text(json.dumps(st, indent=2, sort_keys=True))

    def flush(self) -> dict:
        (self.dir / "leads.json").write_text(json.dumps(self._leads, indent=1))
        with (self.dir / "leads.csv").open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
            w.writeheader()
            for ld in self._leads:
                w.writerow(ld)
        return {"csv": str(self.dir / "leads.csv"), "json": str(self.dir / "leads.json"), "count": len(self._leads)}
