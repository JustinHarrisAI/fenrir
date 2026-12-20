"""Fixture evals: no network, no keys. Run: python3 -m unittest discover -s tests

Each test names the behaviour a stranger relies on: a non-empty lead book, the never-skipped filters,
and a strategist that moves on (with numbers) instead of stalling.
"""
import csv
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
os.environ.update(FENRIR_OFFLINE="1", FENRIR_FIXTURES=str(HERE / "fixtures"), FENRIR_OSM="0",
                  FENRIR_CBP_FILE=str(HERE / "fixtures" / "cbp_mini.csv"),
                  FENRIR_GAZ_FILE=str(HERE / "fixtures" / "gaz_mini.txt"), FENRIR_METRO_MIN_FIT="100")

from fenrir import cli, filters, hunt, metros, plan  # noqa: E402
from fenrir import profile as prof  # noqa: E402
from fenrir.store import FileStore  # noqa: E402

PROFILES = sorted((ROOT / "profiles").glob("*.yaml"))


def quiet(*_):
    pass


class TestLeadBook(unittest.TestCase):
    def test_every_sample_profile_yields_a_non_empty_lead_file(self):
        self.assertGreaterEqual(len(PROFILES), 2)
        for p in PROFILES:
            with tempfile.TemporaryDirectory() as d:
                profile = prof.load(p)
                res = hunt.run(profile, FileStore(d, profile.business), max_passes=50, log=quiet)
                rows = list(csv.DictReader(open(res["files"]["csv"])))
                self.assertGreater(len(rows), 0, p.name)
                self.assertTrue(all(r["name"] and r["lane"] and r["fit_tag"] for r in rows))

    def test_cli_onboard_then_hunt_with_no_keys(self):
        with tempfile.TemporaryDirectory() as d:
            prof_path = Path(d) / "business-profile.yaml"
            with redirect_stdout(io.StringIO()):
                cli.main(["onboard", "--out", str(prof_path), "--yes", "--business", "acme-test",
                          "--home", "Denver, CO", "--radius", "10", "--preset", "custom"])
            # the custom preset lane is called dental_practices; point it at the dental fixture
            data = prof_path.read_text().replace("dental_practices", "dental_practice").replace("osm: []", "osm: [{amenity: dentist}]")
            prof_path.write_text(data)
            with redirect_stdout(io.StringIO()):
                rc = cli.main(["hunt", "--profile", str(prof_path), "--out-dir", d, "--quiet"])
            self.assertEqual(rc, 0)
            self.assertGreater(len((Path(d) / "acme-test" / "leads.csv").read_text().splitlines()), 1)


class TestAlwaysOnFilters(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.profile = prof.load(ROOT / "profiles" / "dental-agency.yaml")
        self.store = FileStore(self.d.name, self.profile.business)
        hunt.run(self.profile, self.store, max_passes=50, log=quiet)
        self.names = {ld["name"]: ld for ld in self.store.leads()}

    def tearDown(self):
        self.d.cleanup()

    def test_lane_exclude_regex(self):
        self.assertNotIn("County Dental Clinic", self.names)

    def test_suppressed_domain(self):
        self.assertNotIn("Agency Office", self.names)

    def test_never_reply_role_address_removed_but_business_kept(self):
        self.assertIn("Jobs Only Dental", self.names)
        self.assertEqual(self.names["Jobs Only Dental"]["email"], "")

    def test_generic_inbox_is_not_a_person(self):
        ld = self.names["Info Dental"]
        self.assertEqual(ld["email"], "")
        self.assertEqual(ld["generic_email"], "info@infodental.test")

    def test_no_duplicates_in_the_book(self):
        seen = set()
        for ld in self.store.leads():
            ks = set(filters.keys(ld))
            self.assertFalse(ks & seen, ld["name"])
            seen |= ks

    def test_classify(self):
        self.assertEqual(filters.classify_email("careers@x.test"), "never")
        self.assertEqual(filters.classify_email("hello@x.test"), "generic")
        self.assertEqual(filters.classify_email("dana.lee@x.test"), "person")


class TestStrategist(unittest.TestCase):
    def test_saturation_is_logged_with_numbers_and_the_hunt_moves_on(self):
        with tempfile.TemporaryDirectory() as d:
            profile = prof.load(ROOT / "profiles" / "dental-agency.yaml")
            store = FileStore(d, profile.business)
            hunt.run(profile, store, max_passes=6, log=quiet)  # night 1 covers the local dental lane only
            res2 = hunt.run(profile, store, max_passes=50, log=quiet)
            moves = store.state()["moves"]
            sat = [m for m in moves if m["decision"] == "lane saturated"]
            self.assertTrue(sat, "a hunted-out lane must be logged")
            self.assertIn("new_rate", sat[0]["numbers"])
            self.assertIn("%", sat[0]["reason"])
            # the second night still ran queries: it opened the national lane's metros instead of stalling
            self.assertGreater(res2["passes"], 0)
            self.assertTrue(any(k.startswith("national_dental_practice@metro:") for k in res2["lanes"]))

    def test_metro_ranking_by_fit_density_with_a_floor(self):
        ranked = metros.rank(["6212"])
        self.assertEqual([m["cbsa"] for m in ranked], ["90002", "90001"])  # 90003 is under the floor
        self.assertEqual(ranked[0]["fit"], 650)
        self.assertEqual(metros.principal_city("Phoenix-Mesa-Chandler, AZ Metro Area"), "Phoenix, AZ")

    def test_widens_radius_when_every_local_lane_is_hunted_out(self):
        with tempfile.TemporaryDirectory() as d:
            profile = prof.load(ROOT / "profiles" / "commercial-cleaning.yaml")  # no national lane
            store = FileStore(d, profile.business)
            for _ in range(3):
                hunt.run(profile, store, max_passes=50, log=quiet)
            st = store.state()
            self.assertGreater(st.get("radius_mi", profile.radius_mi), profile.radius_mi)
            self.assertTrue(any(m["decision"] == "widen radius" for m in st["moves"]))

    def test_plan_names_the_moves(self):
        with tempfile.TemporaryDirectory() as d:
            profile = prof.load(ROOT / "profiles" / "dental-agency.yaml")
            store = FileStore(d, profile.business)
            hunt.run(profile, store, max_passes=50, log=quiet)
            hunt.run(profile, store, max_passes=50, log=quiet)
            md = plan.render(profile, store)
            self.assertIn("lane saturated", md)
            self.assertIn("Metro ranking", md)


class TestSiteFilter(unittest.TestCase):
    def test_teardown_filter_keeps_only_weak_sites(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "p.yaml"
            p.write_text(json.dumps({"business": "site-filter", "geography": {"home": "X", "radius_mi": 5}, "lanes": [{
                "id": "orthodontist", "terms": [], "osm": [{"a": "b"}], "fit_tag": "orthodontist",
                "teardown_filter": {"max_score": 50}}]}))
            fx = json.loads((HERE / "fixtures" / "orthodontist.json").read_text())
            for i, r in enumerate(fx):
                r["teardown_score"] = 20 if i % 2 == 0 else 80
            fxdir = Path(d) / "fx"
            fxdir.mkdir()
            (fxdir / "orthodontist.json").write_text(json.dumps(fx))
            old = os.environ["FENRIR_FIXTURES"]
            os.environ["FENRIR_FIXTURES"] = str(fxdir)
            try:
                profile = prof.load(p)
                store = FileStore(d, profile.business)
                hunt.run(profile, store, max_passes=5, log=quiet)
            finally:
                os.environ["FENRIR_FIXTURES"] = old
            self.assertEqual(len(store.leads()), 3)
            self.assertTrue(all(ld["teardown_score"] <= 50 for ld in store.leads()))



class TestMessyEmails(unittest.TestCase):
    def test_malformed_and_packed_addresses(self):
        from fenrir.filters import clean_emails
        got = clean_emails(["contact form on site", "mailto:Dr.Lee@Smile.test;info@smile.test", "", "jobs@smile.test"], "smile.test")
        self.assertEqual(got, {"person": ["dr.lee@smile.test"], "generic": ["info@smile.test"]})


class TestVerify(unittest.TestCase):
    def test_free_checks(self):
        from fenrir import verify
        os.environ["FENRIR_OFFLINE"] = "1"  # no network in evals
        verify.mx.cache_clear()
        self.assertEqual(verify.check("dr.lee@smile.test"), "mx_ok")      # offline: any non-.invalid domain
        self.assertEqual(verify.check("a@nowhere.invalid"), "no_mx")
        self.assertEqual(verify.check("a@mailinator.com"), "disposable")
        self.assertEqual(verify.check("not an address"), "bad_syntax")
        self.assertEqual(verify.check("a@0-mail.com"), "disposable")      # vendored community list
        self.assertEqual(verify.check("a@x.0-mail.com"), "disposable")    # subdomain of a listed domain
        self.assertEqual(verify.check("a@gmail.com"), "mx_ok")
        ld = verify.apply({"email": "x@gone.invalid", "generic_email": "info@smile.test"})
        self.assertEqual((ld["email"], ld["email_status"], ld["generic_status"]), ("", "no_mx", "mx_ok"))

    def test_plan_reports_checked_addresses(self):
        with tempfile.TemporaryDirectory() as d:
            p = prof.load(ROOT / "profiles" / "dental-agency.yaml")
            st = FileStore(d, p.business)
            hunt.run(p, st, max_passes=4, log=lambda *_: None)
            from fenrir import enrich
            enrich.run(st)
            self.assertIn("takes mail", plan.render(p, st))
            self.assertTrue(all("email_status" in ld for ld in st.leads() if ld.get("email")))


class TestEnrichDeadline(unittest.TestCase):
    def test_no_site_starts_after_the_deadline(self):
        import time
        from fenrir import enrich
        with tempfile.TemporaryDirectory() as d:
            p = prof.load(ROOT / "profiles" / "dental-agency.yaml")
            st = FileStore(d, p.business)
            hunt.run(p, st, max_passes=4, log=lambda *_: None)
            self.assertEqual(enrich.run(st, deadline=time.time() - 1)["checked"], 0)


class TestRowQuality(unittest.TestCase):
    def test_category_labels_are_not_businesses(self):
        from fenrir.filters import generic_name
        for n in ("Chiropractic", "Dental Office", "Law Offices", "", "Event Planning Services"):
            self.assertTrue(generic_name(n), n)
        for n in ("Las Vegas Dental", "Smith Law", "Absolute Dental", "Copper Ridge Events"):
            self.assertFalse(generic_name(n), n)

    def test_site_facts_beat_map_facts(self):
        from fenrir.enrich import correct
        ld = {"website": "gone.test", "phone": "702-555-0100"}
        correct(ld, {"dead": True, "phones": ["7025550199"]})
        self.assertEqual((ld["website"], ld["phone"], ld["phone_map"], ld["phone_source"]),
                         ("", "7025550199", "702-555-0100", "website"))
        ld = {"website": "ok.test", "phone": "(702) 555-0100"}
        correct(ld, {"dead": False, "phones": ["7025550199", "7025550100"]})
        self.assertEqual(ld["phone"], "(702) 555-0100")  # the map phone is on the site: keep it

    def test_country_code_is_the_same_number(self):
        from fenrir.enrich import correct
        ld = {"website": "ok.test", "phone": "702-555-0100"}
        correct(ld, {"dead": False, "phones": ["7025550199"] + [__import__("fenrir.filters", fromlist=["digits"]).digits("tel:+17025550100")]})
        self.assertEqual((ld["phone"], ld.get("phone_source")), ("702-555-0100", None))

    def test_phone_numbers_read_from_page_text(self):
        from fenrir.enrich import US_PHONE
        txt = "Call (702) 435-7234 or 702.435.7234. Fax 1-855-865-7234. Order 12345678901."
        self.assertEqual(["".join(m) for m in US_PHONE.findall(txt)], ["7024357234", "7024357234", "8558657234"])


class TestCoveredArea(unittest.TestCase):
    def test_area_inside_a_hunted_circle_is_skipped_with_numbers(self):
        from types import SimpleNamespace
        from fenrir import strategist
        lane = SimpleNamespace(id="dentists")
        runs = [{"lane": "dentists", "area": "@36.17,-115.14", "pass": "osm|*|r30.0"}]
        got = strategist.covered_by(lane, "@36.03,-114.98", runs, 30)
        self.assertIsNone(got)  # pinned points are never second-guessed
        os.environ.pop("FENRIR_OFFLINE")
        try:
            from unittest import mock
            pts = {"Las Vegas, NV": (36.17, -115.14), "Henderson, NV": (36.04, -114.98), "Reno, NV": (39.53, -119.81)}
            with mock.patch.object(strategist.geo, "circle", lambda a, r: {"lat": pts[a][0], "lng": pts[a][1]}):
                small = [{"lane": "dentists", "area": "Las Vegas, NV", "pass": "osm|*|r10.0"}]
                self.assertIsNone(strategist.covered_by(lane, "Henderson, NV", small, 30))  # smaller circle covers nothing
                runs = [{"lane": "dentists", "area": "Las Vegas, NV", "pass": "osm|*|r30.0"}]
                hit = strategist.covered_by(lane, "Henderson, NV", runs, 30)
                self.assertEqual((hit[0], hit[2]), ("Las Vegas, NV", 30))
                self.assertLess(hit[1], 15)
                self.assertIsNone(strategist.covered_by(lane, "Reno, NV", runs, 30))
        finally:
            os.environ["FENRIR_OFFLINE"] = "1"


class TestEarlyLeadFile(unittest.TestCase):
    def test_lead_file_written_after_first_new_leads(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            p = prof.load(ROOT / "profiles" / "dental-agency.yaml")
            st = FileStore(d, p.business)
            seen = []
            real = st.flush

            def spy():
                seen.append(len(st.leads()))
                return real()
            with mock.patch.object(st, "flush", spy):
                hunt.run(p, st, max_passes=6, log=lambda *_: None)
            self.assertGreaterEqual(len(seen), 2)   # once mid-hunt, once at the end
            self.assertGreater(seen[0], 0)

if __name__ == "__main__":
    unittest.main()
