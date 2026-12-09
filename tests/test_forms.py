"""The other three forms and the optional adapters, all keyless."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
os.environ.update(FENRIR_OFFLINE="1", FENRIR_FIXTURES=str(HERE / "fixtures"), FENRIR_OSM="0",
                  FENRIR_CBP_FILE=str(HERE / "fixtures" / "cbp_mini.csv"), FENRIR_GAZ_FILE=str(HERE / "fixtures" / "gaz_mini.txt"))

from fenrir import adapters, cli  # noqa: E402


class TestMCP(unittest.TestCase):
    def test_handshake_list_and_hunt(self):
        with tempfile.TemporaryDirectory() as d:
            msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                    {"jsonrpc": "2.0", "method": "notifications/initialized"},
                    {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                    {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "fenrir_hunt", "arguments": {
                        "profile": str(ROOT / "profiles" / "dental-agency.yaml"), "max_passes": 10}}}]
            p = subprocess.run([sys.executable, "-m", "fenrir.mcp_server"], input="\n".join(map(json.dumps, msgs)) + "\n",
                               capture_output=True, text=True, cwd=ROOT, env=dict(os.environ, FENRIR_OUT=d), timeout=120)
            replies = [json.loads(x) for x in p.stdout.splitlines()]
            self.assertEqual([r["id"] for r in replies], [1, 2, 3])
            self.assertEqual({t["name"] for t in replies[1]["result"]["tools"]},
                             {"fenrir_hunt", "fenrir_plan", "fenrir_leads", "fenrir_onboard"})
            out = json.loads(replies[2]["result"]["content"][0]["text"])
            self.assertGreater(out["new"], 0)


class TestMCPOnboardPath(unittest.TestCase):
    def test_refuses_paths_outside_the_folder_and_overwrites(self):
        from fenrir import mcp_server
        base = {"business": "x", "home": "Austin, TX", "buyer": "law firms"}
        for bad in ("/tmp/p.yaml", "../p.yaml", "p.txt"):
            with self.assertRaises(ValueError):
                mcp_server.call("fenrir_onboard", dict(base, out=bad))
        with tempfile.TemporaryDirectory() as d:
            cwd = os.getcwd()
            os.chdir(d)
            try:
                mcp_server.call("fenrir_onboard", dict(base, out="p.yaml"))
                with self.assertRaises(FileExistsError):
                    mcp_server.call("fenrir_onboard", dict(base, out="p.yaml"))
            finally:
                os.chdir(cwd)


class TestOnboardFrom(unittest.TestCase):
    def test_sample_profile_onboards(self):
        with tempfile.TemporaryDirectory() as d:
            with redirect_stdout(io.StringIO()) as buf:
                cli.main(["onboard", "--from", str(ROOT / "profiles" / "commercial-cleaning.yaml"), "--out", f"{d}/p.yaml"])
            self.assertIn("lanes", buf.getvalue())
            self.assertTrue(Path(d, "p.yaml").exists())


class TestAdapters(unittest.TestCase):
    LEADS = [{"name": "Cold Co", "email": "a@cold.test", "fit_tag": "x"},
             {"name": "Warm Co", "email": "b@warm.test", "fit_tag": "x", "warm": True}]

    def test_off_unless_key_and_flag(self):
        for name in adapters.ADAPTERS:
            self.assertFalse(adapters.configured(name))
            self.assertEqual(adapters.push(name, self.LEADS)["pushed"], 0)

    def test_pushes_warm_leads_only(self):
        sent = []

        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def opener(req, timeout=0):
            sent.append(json.loads(req.data))
            return Resp()
        env = {"HUBSPOT_TOKEN": "t", "FENRIR_HUBSPOT_ENABLE": "1"}
        old = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        try:
            res = adapters.push("hubspot", self.LEADS, opener=opener)
        finally:
            for k, v in old.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        self.assertEqual((res["pushed"], res["skipped"]), (1, 1))
        self.assertEqual(sent[0]["properties"]["name"], "Warm Co")



class TestDemo(unittest.TestCase):
    def test_demo_shows_a_saturated_lane_and_the_hunt_moving_on(self):
        with tempfile.TemporaryDirectory() as d:
            with redirect_stdout(io.StringIO()) as buf:
                rc = cli.main(["demo", "--out-dir", d])
            out = buf.getvalue()
            self.assertEqual(rc, 0)
            self.assertIn("lane saturated", out)
            self.assertIn("new-unique", out)
            self.assertIn("national_dental_practice", out)   # night 2 opened the ranked metros
            self.assertTrue(Path(d, "sample-dental-agency-demo", "plan.md").exists())


class TestFailLoud(unittest.TestCase):
    def test_every_query_failing_is_exit_2_not_an_empty_success(self):
        from unittest import mock
        from fenrir.sources import fixture
        with tempfile.TemporaryDirectory() as d, mock.patch.object(fixture, "search", side_effect=TimeoutError("source down")):
            with redirect_stdout(io.StringIO()):
                rc = cli.main(["hunt", "--profile", str(ROOT / "profiles" / "dental-agency.yaml"), "--out-dir", d,
                               "--passes", "3", "--quiet"])
        self.assertEqual(rc, 2)

if __name__ == "__main__":
    unittest.main()
