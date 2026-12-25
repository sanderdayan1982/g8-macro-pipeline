"""Las líneas swap de la Fed entran solas (orden de Sander, 25-dic-2026). Sin red: transporte inyectado."""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import swpt_catchup as C  # noqa: E402
from g8common import ingest as ING  # noqa: E402
from g8fakes import Clock  # noqa: E402

BASE = [("2026-12-02", 118.0), ("2026-12-09", 121.0), ("2026-12-16", 114.0)]


def T(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)


class Due(unittest.TestCase):
    def test_only_after_the_official_hour_of_the_next_release(self):
        last = date(2026, 12, 16)
        self.assertFalse(C.due(last, T("2026-12-22T15:47Z")))
        self.assertFalse(C.due(last, T("2026-12-24T21:20Z")))            # 16:20 en Nueva York
        self.assertTrue(C.due(last, T("2026-12-24T23:17Z")))
        self.assertTrue(C.due(last, T("2026-12-28T13:17Z")), "publicación retrasada: sigue mirando el lunes")
        self.assertFalse(C.due(date(2026, 7, 1), T("2026-07-09T20:10Z")))    # horario de verano: 16:10
        self.assertTrue(C.due(date(2026, 7, 1), T("2026-07-09T20:40Z")))
        self.assertTrue(C.due(None, T("2026-12-22T15:47Z")))


class Run(unittest.TestCase):
    def setUp(self):
        clean = {k: v for k, v in os.environ.items() if not k.startswith("G8_") and k != "FRED_API_KEY"}
        env = mock.patch.dict(os.environ, clean, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        (self.tmp / "data").mkdir()
        (self.tmp / "sources").mkdir()
        shutil.copy(ROOT / "sources/registry.csv", self.tmp / "sources/registry.csv")
        (self.tmp / "data/SWPT.csv").write_text(C.F.render(dict(BASE), "FRED.SWPT/api"))
        self.asked, self.rows = [], BASE + [("2026-12-23", 116.0)]
        old = ING.TEST_CLOCK, ING.TEST_TRANSPORT
        self.addCleanup(lambda: (setattr(ING, "TEST_CLOCK", old[0]), setattr(ING, "TEST_TRANSPORT", old[1])))
        ING.TEST_TRANSPORT = self.transport

    def transport(self, method, url, headers, body, ct, rt, tt):
        self.asked.append(url)
        if "api.stlouisfed" in url:
            return (200, {"content-type": "application/json"}, json.dumps({"observations": [{"date": d, "value": str(v)} for d, v in self.rows]}).encode())
        return (200, {"content-type": "text/csv"}, ("observation_date,SWPT\n" + "".join("%s,%s\n" % r for r in self.rows)).encode())

    def go(self, when):
        ING.TEST_CLOCK = Clock(T(when).timestamp())
        out = io.StringIO()
        with redirect_stdout(out):
            rc = C.run(self.tmp)
        return rc, out.getvalue()

    def last(self):
        return (self.tmp / "data/SWPT.csv").read_text().splitlines()[-1]

    def test_not_due_makes_no_request_and_writes_nothing(self):
        self.assertEqual(self.go("2026-12-23T15:47Z")[0], 0)
        self.assertEqual(self.asked, [])
        self.assertFalse((self.tmp / "data/_ingest").exists())

    def test_delayed_release_enters_alone_the_day_it_appears(self):
        new, self.rows = self.rows, BASE
        self.assertEqual(self.go("2026-12-24T23:17Z")[0], 0)
        self.assertTrue(self.last().startswith("2026-12-16"))
        self.rows = new
        self.assertEqual(self.go("2026-12-28T23:17Z")[0], 0)
        self.assertEqual(self.last(), "2026-12-23,116.0000,FRED.SWPT/fredgraph")
        rec = json.loads((self.tmp / "data/_ingest/latest/actions__fetch_swpt.json").read_text())
        self.assertEqual((rec["rc"], rec["files"]["SWPT.csv"]["src_max"]), (0, "20261223"))
        self.asked.clear()
        self.go("2026-12-29T13:17Z")
        self.assertEqual(self.asked, [], "ya está: no vuelve a preguntar hasta el jueves")

    def test_a_crisis_jump_enters_the_first_time(self):
        self.rows = BASE + [("2026-12-23", 450000.0)]                     # marzo de 2020 llegó a ese nivel
        self.assertEqual(self.go("2026-12-28T23:17Z")[0], 0)
        self.assertTrue(self.last().startswith("2026-12-23,450000"))

    def test_the_key_never_reaches_a_log(self):
        os.environ["FRED_API_KEY"] = "k" * 32
        rc, out = self.go("2026-12-28T23:17Z")
        self.assertEqual((rc, self.last()), (0, "2026-12-23,116.0000,FRED.SWPT/api"))
        text = out + "".join(f.read_text() for f in (self.tmp / "data").rglob("*") if f.is_file())
        self.assertNotIn("k" * 32, text)

    def test_source_down_is_a_failure_and_keeps_the_file(self):
        ING.TEST_TRANSPORT = lambda *a: (500, {}, b"")
        self.assertEqual(self.go("2026-12-28T23:17Z")[0], 1)
        self.assertTrue(self.last().startswith("2026-12-16"))


class Wiring(unittest.TestCase):
    def test_intraday_runs_it_before_health_with_the_key_by_name(self):
        t = (ROOT / ".github/workflows/intraday_fetch.yml").read_text(encoding="utf-8")
        i = t.index("python scripts/swpt_catchup.py")
        self.assertLess(i, t.index("python scripts/health_monitor.py"))
        self.assertIn("secrets.FRED_API_KEY", t[i - 200:i])

    def test_one_missing_weekly_release_is_waiting_and_two_are_not(self):
        js = (ROOT / "docs/js/health.js").read_text(encoding="utf-8")
        a, b = js.index("    function weekdays(a, b)"), js.index("    function split(issues)")

        def waiting(expected, freq="weekly:THU", cause="CONSULTADA_SIN_NOVEDAD", flags=()):
            x = {"state": "OVERDUE", "cause": cause, "have_max": "2026-12-16", "expected_obs": expected, "publication_frequency": freq, "flags": list(flags)}
            return json.loads(subprocess.check_output(["node", "-e", js[a:b] + "console.log(JSON.stringify(isWaiting(%s)))" % json.dumps(x)], text=True))
        self.assertTrue(waiting("2026-12-23"))
        self.assertFalse(waiting("2026-12-30"))
        self.assertFalse(waiting("2026-12-23", freq="daily"))
        self.assertFalse(waiting("2026-12-23", cause=None))
        self.assertFalse(waiting("2026-12-23", flags=["LAST_FETCH_FAILED"]))

    def test_bundesbank_linkers_have_no_christmas_eve(self):
        rows = (ROOT / "sources/freshness_outputs.csv").read_text(encoding="utf-8")
        self.assertIn("RY_G8_EUR.csv,EUR_RY,TARGET|BBK_PAR_CLOSED,", rows)
        days = [x[:8] for x in (ROOT / "data/RY_G8_EUR.csv").read_text().splitlines() if x[4:8] in ("1224", "1231")]
        self.assertEqual(days, [], "la hoja del Bundesbank nunca ha tenido dato el 24 ni el 31 de diciembre")


if __name__ == "__main__":
    unittest.main()
