"""Nightly fixes: promotion to fenrir.contacts, strategist saturation, teardown_filter.require_website. No network, no database."""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
os.environ.update(FENRIR_OFFLINE="1", FENRIR_FIXTURES=str(HERE / "fixtures"), FENRIR_OSM="0")

from fenrir import hunt, strategist  # noqa: E402
from fenrir.profile import Lane, Profile  # noqa: E402


def lane(**kw):
    base = dict(id="l1", priority=1, scope="local", terms=["dentist"], osm=["amenity=dentist"], fit_tag="t",
                audience="buyer", areas=["A", "B"])
    base.update(kw)
    return Lane(**base)


class FakeStore:
    def __init__(self, runs=(), state=None):
        self._runs, self._state, self.rows = list(runs), state or {}, []

    def state(self):
        return self._state

    def runs(self):
        return self._runs

    def save_state(self, st):
        self._state = st

    def known(self, ks):
        return False

    def add(self, leads):
        self.rows += leads
        return len(leads)

    def log_run(self, row):
        self._runs.append(row)

    def flush(self):
        return {}


def run_row(area, pass_id, status="ok", found=5, new=5, dupes=0, lane_id="l1", rid="r1"):
    return {"lane": lane_id, "area": area, "pass": pass_id, "status": status, "found": found, "new": new,
            "dupes": dupes, "run_id": rid, "ts": "2026-12-09T19:00:00"}


PROFILE = lambda ln: Profile(business="b", home="A", radius_mi=25, lanes=[ln])  # noqa: E731
CIRCLE = lambda area, r: {"name": area, "lat": {"A": 36.0, "B": 36.01}.get(area, 40.0), "lng": -115.0, "radius_m": 1}  # noqa: E731


class TestStrategist(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(strategist.geo, "circle", CIRCLE)
        p.start()
        self.addCleanup(p.stop)

    def test_reopens_saturated_lane_when_new_passes_exist(self):
        ln = lane(areas=["A"])
        osm_only = lambda l, a: ["osm|*|r25"]  # noqa: E731
        both = lambda l, a: ["osm|*|r25", "gosom|dentist|r25"]  # noqa: E731
        store = FakeStore([run_row("A", "osm|*|r25")], {"saturated": [["l1", "A"]]})
        self.assertIsNone(strategist.next_target(PROFILE(ln), store, osm_only, frozenset(), )["lane"])
        store = FakeStore([run_row("A", "osm|*|r25")], {"saturated": [["l1", "A"]]})
        tgt = strategist.next_target(PROFILE(ln), store, both)
        self.assertEqual((tgt["lane"].id, tgt["area"]), ("l1", "A"))
        self.assertIn("lane reopened", [m["decision"] for m in tgt["moves"]])
        self.assertNotIn(["l1", "A"], store.state()["saturated"])

    def test_error_run_advances_to_next_area(self):
        ln = lane()
        passes = lambda l, a: ["osm|*|r25"]  # noqa: E731
        # Overpass failed for A: A was worked this run (exclude). B must be picked, not "nothing to do".
        store = FakeStore([run_row("A", "osm|*|r25", status="error", found=0, new=0)])
        tgt = strategist.next_target(PROFILE(ln), store, passes, {("l1", "A")})
        self.assertEqual(tgt["area"], "B")
        self.assertNotIn("area covered", [m["decision"] for m in tgt["moves"]])

    def test_errored_pass_does_not_cover_a_neighbour(self):
        ln = lane()
        self.assertIsNone(strategist.covered_by(ln, "B", [run_row("A", "osm|*|r25", status="error")], 25))
        self.assertIsNotNone(strategist.covered_by(ln, "B", [run_row("A", "osm|*|r25")], 25))

    def test_overlap_is_osm_only(self):
        ln = lane()
        self.assertIsNone(strategist.covered_by(ln, "B", [run_row("A", "gosom|dentist|r25")], 25))
        passes = lambda l, a: ["osm|*|r25", "gosom|dentist|r25"]  # noqa: E731
        runs = [run_row("A", "osm|*|r25"), run_row("A", "gosom|dentist|r25")]
        tgt = strategist.next_target(PROFILE(ln), FakeStore(runs), passes, {("l1", "A")})
        self.assertEqual(tgt["area"], "B")  # B still has its Maps pass, so the OSM overlap does not drop it
        self.assertNotIn("area covered", [m["decision"] for m in tgt["moves"]])
        osm_only = lambda l, a: ["osm|*|r25"]  # noqa: E731
        tgt = strategist.next_target(PROFILE(ln), FakeStore(runs), osm_only, {("l1", "A")})
        self.assertIn("area covered", [m["decision"] for m in tgt["moves"]])


class TestRequireWebsite(unittest.TestCase):
    def test_lane_flags(self):
        self.assertFalse(lane().require_website)
        self.assertFalse(lane(teardown_filter={"max_score": 30}).require_website)
        self.assertTrue(lane(teardown_filter={"require_website": True}).require_website)
        self.assertEqual(lane(teardown_filter={"max_score": 30}).max_score, 30)
        self.assertEqual(lane(teardown_filter={"require_website": True}).max_score, 50)

    def _hunt(self, ln):
        class Src:
            NAME = "fixture"

            def search(self, lane_, term, circle):
                return [{"name": "Alpha Smiles", "website": "https://alpha-smiles.com", "phone": "7025550101", "teardown_score": 10},
                        {"name": "Beta Smiles", "website": "", "phone": "7025550102", "teardown_score": 0},
                        {"name": "Gamma Smiles", "website": "https://gamma-smiles.com", "phone": "7025550103", "teardown_score": 90}]

        store = FakeStore()
        with mock.patch.object(hunt.sources, "enabled", lambda: [Src()]), \
                mock.patch.object(hunt.geo, "circle", CIRCLE), mock.patch.object(strategist.geo, "circle", CIRCLE), \
                mock.patch.dict(os.environ, {"FENRIR_FIXTURES": str(HERE / "fixtures")}):
            hunt.run(PROFILE(ln), store, max_seconds=5, max_passes=1, log=lambda *_: None)
        return sorted(r["name"] for r in store.rows)

    def test_default_keeps_no_website_targets(self):
        self.assertEqual(self._hunt(lane(areas=["A"], teardown_filter={"max_score": 50})), ["Alpha Smiles", "Beta Smiles"])

    def test_require_website_drops_them(self):
        got = self._hunt(lane(areas=["A"], teardown_filter={"max_score": 50, "require_website": True}))
        self.assertEqual(got, ["Alpha Smiles"])


class FakeCursor:
    def __init__(self, conn):
        self.conn, self.rowcount = conn, 0

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params):
        self.conn.calls.append((sql, params))
        self.rowcount = self.conn.rowcounts.pop(0)


class FakeConn:
    def __init__(self, rowcounts):
        self.calls, self.rowcounts = [], list(rowcounts)

    def cursor(self):
        return FakeCursor(self)


class TestPromotion(unittest.TestCase):
    def store(self, rowcounts):
        from fenrir_jhai.neon_store import NeonStore
        s = NeonStore.__new__(NeonStore)
        s.business, s.conn = "acme", FakeConn(rowcounts)
        return s

    def test_promotes_unverified_for_this_business_only(self):
        s = self.store([3])
        self.assertEqual(s.promote_contacts("2026-12-10 19:10:00"), 3)
        sql, params = s.conn.calls[0]
        self.assertEqual((params["client"], params["tag"]), ("acme", "nightly-unverified"))
        self.assertIn("INSERT INTO fenrir.contacts", sql)
        self.assertIn("t.client = %(client)s", sql)

    def test_skips_quarantined_and_unverified_checks(self):
        from fenrir_jhai.neon_store import PROMOTE_SQL
        self.assertIn("check_result = 'mx_ok'", PROMOTE_SQL)
        self.assertIn("(quarantin|mismatch)", PROMOTE_SQL)

    def test_idempotent_guards(self):
        from fenrir_jhai.neon_store import PROMOTE_SQL
        self.assertIn("NOT EXISTS", PROMOTE_SQL)
        self.assertIn("lower(x.email) = lower(bc.value)", PROMOTE_SQL)
        self.assertIn("ON CONFLICT DO NOTHING", PROMOTE_SQL)
        s = self.store([2, 0])  # the rerun inserts nothing
        self.assertEqual(s.promote_contacts("t"), 2)
        self.assertEqual(s.promote_contacts("t"), 0)

    def test_never_probes_or_marks_verified(self):
        from fenrir_jhai.neon_store import PROMOTE_SQL
        self.assertNotIn("'verified'", PROMOTE_SQL)
        self.assertNotIn("smtp", PROMOTE_SQL.lower())

    def test_columns_exist_in_prod_contacts(self):
        """Every promoted column is a real fenrir.contacts column (prod shape 2026-12-04); no email_status."""
        import re
        from fenrir_jhai.neon_store import PROMOTE_SQL
        prod = {"contact_id", "client_slug", "segment", "first_name", "last_name", "email", "company", "title",
                "category", "industry", "city", "website", "phone", "source", "source_url", "scraped_at",
                "check_result", "checked_at", "email_type", "decision_maker", "org_id", "linkedin_url",
                "matched_person_id"}
        cols = re.search(r"INSERT INTO fenrir\.contacts \(([^)]*)\)", PROMOTE_SQL).group(1)
        cols = [c.strip() for c in cols.split(",")]
        self.assertTrue(set(cols) <= prod, set(cols) - prod)
        self.assertNotIn("email_status", PROMOTE_SQL)
        self.assertIn("'mx_ok'", PROMOTE_SQL)

    def test_skips_suppressed_targets(self):
        from fenrir_jhai.neon_store import PROMOTE_SQL
        self.assertIn("NOT t.suppressed", PROMOTE_SQL)
        self.assertIn("do_not_contact", PROMOTE_SQL)


if __name__ == "__main__":
    unittest.main()
