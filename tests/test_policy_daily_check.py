"""Comprobación diaria de los cinco tipos oficiales (orden de Sander 25-dic-2026). Sin red: transporte inyectado."""
import csv
import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import health_evidence as HE  # noqa: E402
import policy_daily_check as P  # noqa: E402
from g8common import ingest as ING  # noqa: E402
from g8fakes import Clock  # noqa: E402

NOW = datetime(2026, 12, 24, 21, 40, tzinfo=timezone.utc)
BOE = '<h2>Current Bank Rate</h2><p>4%</p><span>Next due: 4 February 2027</span><p>Current inflation rate 3.6%</p>'
BOJ = ('<td>Interest Rate Applied to the <b>Complementary Deposit Facility</b></td><td>1.5 %</td><td>since December 21, 2026</td>'
       '<h3>Next Monetary Policy Meeting Date</h3><p>January 21 and 22, 2027</p>')
SNB = ('<item><title>CH: 0.25 SNBLZ 2026-12-21 SNB SNB policy rate</title></item>'
       '<item><title>CH: 0.00 SNBLZ 2026-12-24 SNB SNB policy rate</title></item>')
RBA = ('<table><tr><td>10 Feb 2027</td><td>+0.25</td><td>5.10</td></tr><tr><td>9 Dec 2026</td><td>0.00</td><td>4.85</td></tr>'
       '<tr><td>4 Nov 2026</td><td>+0.25</td><td>4.85</td></tr><tr><td>30 Sep 2026</td><td>+0.25</td><td>4.60</td></tr></table>')
MEETINGS = ("# fixture\ncountry,decision_date,source,note,verified\nGB,2027-02-04,x,,\nGB,2027-03-18,x,,\nJP,2027-01-22,x,,\n"
            "CH,2027-03-18,x,,\nAU,2027-02-09,x,,\nNZ,2027-02-10,x,,\n")
NOTE = {"GB_POLICY.csv": 4.0, "JP_POLICY.csv": 1.5, "AU_POLICY.csv": 4.85, "NZD_OCR.csv": 3.0, "CH_POLICY.csv": 0.0}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "data/manual").mkdir(parents=True)
        (self.tmp / "data/_ingest").mkdir()
        (self.tmp / "sources").mkdir()
        shutil.copy(ROOT / "sources/calendars.csv", self.tmp / "sources/calendars.csv")
        (self.tmp / "data/manual/cb_meetings.csv").write_text(MEETINGS)
        self.note = {"policies": {n: {"rate": r, "effective_on_or_before": "2026-11-01", "verified_at": "2026-12-15T00:00:00Z",
                                      "expires_at": "2026-12-22T00:00:00Z", "next_review_at": "2027-02-04T00:00:00Z",
                                      "source": "https://example.org/x", "calendar_source": "https://example.org/y"}
                                  for n, r in NOTE.items()}}
        (self.tmp / "sources/policy_evidence.json").write_text(json.dumps(self.note))
        for n, r in NOTE.items():
            self.series(n, r)
        (self.tmp / "data/NZD_OCR_RBNZ.csv").write_text("Date,Value\n2026-12-22,3.0\n2026-12-23,3.0\n")
        self.pages = {"bankofengland": (200, BOE), "boj.or.jp": (200, BOJ), "snb.ch": (200, SNB), "rba.gov.au": (200, RBA)}
        self.asked = []
        self.clock(NOW)
        ING.TEST_TRANSPORT = self.transport

    def tearDown(self):
        ING.TEST_TRANSPORT = ING.TEST_CLOCK = None
        shutil.rmtree(self.tmp)

    def clock(self, when):
        ING.TEST_CLOCK = Clock(when.timestamp())

    def series(self, name, rate):
        head, row = ("DATE,CLOSE", "20261222,%s") if name != "NZD_OCR.csv" else ("Date,Value", "2026-12-22,%s")
        (self.tmp / "data" / name).write_text(head + "\n" + row % rate + "\n")

    def transport(self, method, url, headers, body, ct, rt, tt):
        self.asked.append(url)
        for host, (status, text) in self.pages.items():
            if host in url:
                return status, {"content-type": "text/html; charset=utf-8"}, text.encode()
        raise AssertionError("consulta no prevista: " + url)

    def run_check(self):
        with redirect_stdout(io.StringIO()):
            rc = P.run(self.tmp)
        return rc, json.loads((self.tmp / P.STATE_REL).read_text())["checks"]

    def health(self, name, now=None):
        now = now or NOW + timedelta(hours=1)
        pol = HE.with_daily_checks(self.note["policies"], json.loads((self.tmp / P.STATE_REL).read_text()))
        item = {"file": name, "status": "CURRENT"}
        HE.refine(self.tmp, now, item, pol)
        return item


class Match(Base):
    def test_all_match_renews_and_keeps_proof(self):
        before = (self.tmp / "sources/policy_evidence.json").read_bytes()
        rc, checks = self.run_check()
        self.assertEqual(rc, 0)
        self.assertEqual({c["result"] for c in checks.values()}, {"MATCH"})
        self.assertEqual(set(checks), set(NOTE))
        self.assertEqual((self.tmp / "sources/policy_evidence.json").read_bytes(), before, "la nota del dueño no se toca")
        for c in checks.values():
            v = datetime.fromisoformat(c["verified_at"].replace("Z", "+00:00"))
            e = datetime.fromisoformat(c["expires_at"].replace("Z", "+00:00"))
            self.assertTrue(v < e <= v + timedelta(days=7))
        log = [json.loads(x) for x in (self.tmp / P.LOG_REL).read_text().splitlines()]
        self.assertEqual(len(log), 5)
        self.assertTrue(all(len(x["sha256"]) == 64 and x["read"] and x["url"].startswith("https://") for x in log))
        for name in NOTE:
            self.assertEqual(self.health(name)["state"], "VERIFIED_POLICY", name)

    def test_rbnz_page_is_never_requested(self):
        self.run_check()
        self.assertFalse([u for u in self.asked if "rbnz" in u])

    def test_expiry_never_passes_the_next_meeting(self):
        (self.tmp / "data/manual/cb_meetings.csv").write_text(MEETINGS.replace("JP,2027-01-22", "JP,2026-12-28"))
        self.pages["boj.or.jp"] = (200, BOJ.replace("January 21 and 22, 2027", "December 27 and 28, 2026"))
        self.assertEqual(self.run_check()[1]["JP_POLICY.csv"]["expires_at"], "2026-12-28T00:00:00Z")

    def test_decision_day_waits_for_the_announcement(self):
        (self.tmp / "data/manual/cb_meetings.csv").write_text(MEETINGS + "GB,2026-12-24,x,,\n")
        self.clock(NOW.replace(hour=9))
        rc, checks = self.run_check()
        self.assertEqual((rc, checks["GB_POLICY.csv"]["result"]), (0, "WAIT_DECISION"))
        self.assertIsNone(checks["GB_POLICY.csv"]["verified_at"])
        self.clock(NOW)
        self.assertEqual(self.run_check()[1]["GB_POLICY.csv"]["result"], "MATCH")


class NoRenewal(Base):
    def assert_warns(self, name):
        rec = json.loads((self.tmp / "data/_ingest/latest/actions__policy_daily_check.json").read_text())
        self.assertEqual(rec["rc"], 1)
        self.assertTrue(any(name in e["detail"] for e in rec["errors"]), rec["errors"])

    def test_other_rate_does_not_renew_warns_and_cancels_previous_green(self):
        self.run_check()
        self.assertEqual(self.health("GB_POLICY.csv")["status"], "CURRENT")
        self.clock(NOW + timedelta(days=1))
        self.pages["bankofengland"] = (200, BOE.replace("4%", "3.75%"))
        rc, checks = self.run_check()
        self.assertEqual((rc, checks["GB_POLICY.csv"]["result"]), (1, "MISMATCH"))
        self.assertNotIn("expires_at", checks["GB_POLICY.csv"])
        self.assert_warns("GB_POLICY.csv")
        item = self.health("GB_POLICY.csv", NOW + timedelta(days=1, hours=1))
        self.assertEqual((item["status"], item["state"]), ("ERROR", "POLICY_MISMATCH"))
        self.assertEqual(self.health("JP_POLICY.csv", NOW + timedelta(days=1, hours=1))["status"], "CURRENT")

    def test_our_series_differs_from_official(self):
        self.series("AU_POLICY.csv", 4.6)
        self.assertEqual(self.run_check()[1]["AU_POLICY.csv"]["result"], "MISMATCH")

    def test_moved_meeting_is_a_mismatch(self):
        self.pages["bankofengland"] = (200, BOE.replace("4 February", "11 February"))
        self.assertEqual(self.run_check()[1]["GB_POLICY.csv"]["result"], "MISMATCH")

    def test_silent_site_keeps_previous_expiry_without_extending_it(self):
        first = self.run_check()[1]["CH_POLICY.csv"]
        self.clock(NOW + timedelta(days=2))
        self.pages["snb.ch"] = (403, "blocked")
        rc, checks = self.run_check()
        self.assertEqual((rc, checks["CH_POLICY.csv"]["result"]), (1, "UNREADABLE"))
        self.assertEqual(checks["CH_POLICY.csv"]["expires_at"], first["expires_at"])
        self.assert_warns("CH_POLICY.csv")
        self.assertEqual(self.health("CH_POLICY.csv", NOW + timedelta(days=3))["status"], "CURRENT")
        self.assertEqual(self.health("CH_POLICY.csv", NOW + timedelta(days=8))["state"], "EVIDENCE_EXPIRED")

    def test_redesigned_page_is_unreadable_not_a_match(self):
        for host in list(self.pages):
            self.pages[host] = (200, "<html><body>Welcome 4% 1.5 % 4.85</body></html>")
        rc, checks = self.run_check()
        self.assertEqual(rc, 1)
        self.assertEqual({n: c["result"] for n, c in checks.items() if n != "NZD_OCR.csv"},
                         dict.fromkeys(["GB_POLICY.csv", "JP_POLICY.csv", "CH_POLICY.csv", "AU_POLICY.csv"], "UNREADABLE"))

    def test_late_rbnz_table_does_not_renew(self):
        (self.tmp / "data/NZD_OCR_RBNZ.csv").write_text("Date,Value\n2026-12-10,3.0\n")
        self.assertEqual(self.run_check()[1]["NZD_OCR.csv"]["result"], "UNREADABLE")

    def test_owner_change_of_rate_voids_automatic_renewal(self):
        self.run_check()
        self.note["policies"]["GB_POLICY.csv"].update(rate=3.75, effective_on_or_before="2026-12-23")
        pol = HE.with_daily_checks(self.note["policies"], json.loads((self.tmp / P.STATE_REL).read_text()))
        self.assertEqual(pol["GB_POLICY.csv"], self.note["policies"]["GB_POLICY.csv"])


class Parsers(unittest.TestCase):
    def test_values(self):
        d = date(2026, 12, 24)
        self.assertEqual(P.parse_rba(RBA, d)["rate"], 4.85)
        self.assertEqual(P.parse_rba(RBA, date(2027, 2, 10))["rate"], 5.10)
        self.assertEqual((P.parse_boj(BOJ, d)["rate"], P.parse_boj(BOJ, d)["next"]), (1.5, date(2027, 1, 22)))
        self.assertEqual(P.parse_boj(BOJ.replace("January 21 and 22", "April 30 and May 1"), d)["next"], date(2027, 5, 1))
        self.assertEqual(P.parse_snb(SNB, d)["rate"], 0.0)
        self.assertEqual(P.parse_snb("<title>CH: -0.25 SNBLZ 2026-12-24 SNB x</title>", d)["rate"], -0.25)
        with self.assertRaises(P.CheckError):
            P.parse_snb(SNB, date(2027, 1, 15))


class Wiring(unittest.TestCase):
    def test_daily_runs_it_after_the_policy_series_and_before_the_alerts(self):
        t = (ROOT / ".github/workflows/daily_update.yml").read_text(encoding="utf-8")
        i = t.index("python scripts/policy_daily_check.py")
        self.assertGreater(i, t.index("fetch_bis_policy.py AU"))
        self.assertLess(i, t.index("g8step.py --ledger daily"))
        self.assertLess(i, t.index("- name: Ingest watch"))
        with (ROOT / "sources/ingest_inventory.csv").open(encoding="utf-8") as fh:
            self.assertIn("scripts/policy_daily_check.py", [r["script"] for r in csv.DictReader(fh)])
        self.assertIn("with_daily_checks", (ROOT / "scripts/health_monitor.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
