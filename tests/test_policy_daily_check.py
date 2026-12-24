"""Tipos oficiales leídos en el banco central: si coinciden se renuevan y si cambian ENTRAN SOLOS (órdenes de Sander,
25-dic-2026). Sin red: transporte inyectado."""
import csv
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import health_evidence as HE  # noqa: E402
import policy_daily_check as P  # noqa: E402
from g8common import ingest as ING  # noqa: E402
from g8common import policy_decisions as PD  # noqa: E402
from g8fakes import Clock  # noqa: E402

NOW = datetime(2026, 12, 24, 21, 40, tzinfo=timezone.utc)
BOE = '<h2>Current Bank Rate</h2><p>4%</p><span>Next due: 4 February 2027</span><p>Current inflation rate 3.6%</p>'
BOJ = ('<td>Interest Rate Applied to the <b>Complementary Deposit Facility</b></td><td>1.5 %</td><td>since December 21, 2026</td>'
       '<h3>Next Monetary Policy Meeting Date</h3><p>January 21 and 22, 2027</p>')
SNB = ('<item><title>CH: 0.25 SNBLZ 2026-12-21 SNB SNB policy rate</title></item>'
       '<item><title>CH: 0.00 SNBLZ 2026-12-24 SNB SNB policy rate</title></item>')
RBA = ('<table><tr><td>9 Dec 2026</td><td>0.00</td><td>4.85</td></tr>'
       '<tr><td>4 Nov 2026</td><td>+0.25</td><td>4.85</td></tr><tr><td>30 Sep 2026</td><td>+0.25</td><td>4.60</td></tr></table>')
RBA_AHEAD = RBA.replace('<table>', '<table><tr><td>10 Feb 2027</td><td>+0.25</td><td>5.10</td></tr>')
MEETINGS = ("# fixture\ncountry,decision_date,source,note,verified\nGB,2027-02-04,x,,\nGB,2027-03-18,x,,\nJP,2027-01-22,x,,\n"
            "CH,2027-03-18,x,,\nAU,2027-02-09,x,,\nNZ,2027-02-10,x,,\n")
NOTE = {"GB_POLICY.csv": 4.0, "JP_POLICY.csv": 1.5, "AU_POLICY.csv": 4.85, "NZD_OCR.csv": 3.0, "CH_POLICY.csv": 0.0}


class Base(unittest.TestCase):
    def setUp(self):
        # Otros tests del mismo proceso dejan G8_JOB_* en el entorno (plazo del job real); aquí el reloj es simulado.
        clean = {k: v for k, v in os.environ.items() if not k.startswith("G8_")}
        env = mock.patch.dict(os.environ, clean, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "data/manual").mkdir(parents=True)
        (self.tmp / "data/_ingest").mkdir()
        (self.tmp / "sources").mkdir()
        for f in ("calendars.csv", "registry.csv"):
            shutil.copy(ROOT / "sources" / f, self.tmp / "sources" / f)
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

    def series(self, name, rate, last="20261222"):
        rows = "".join("%s,%.4f,%.4f,%.4f,%.4f,0\r\n" % (d, rate, rate, rate, rate) for d in ("20261218", "20261221", last))
        (self.tmp / "data" / name).write_bytes(("DATE,OPEN,HIGH,LOW,CLOSE,VOLUME\r\n" + rows).encode())

    def last(self, name):
        return PD.read_published(str(self.tmp / "data" / name))[-1]

    def auto(self):
        return [(d["country"], str(d["effective"]), d["rate"]) for d in PD._load(str(self.tmp), PD.AUTO_FILE)]

    def transport(self, method, url, headers, body, ct, rt, tt):
        self.asked.append(url)
        for host, (status, text) in self.pages.items():
            if host in url:
                return status, {"content-type": "text/html; charset=utf-8"}, text.encode()
        raise AssertionError("consulta no prevista: " + url)

    def run_check(self, **kw):
        with redirect_stdout(io.StringIO()):
            rc = P.run(self.tmp, **kw)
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


class RateChange(Base):
    """«TODOS LOS CAMBIOS QUE HAGAN ELLOS DEBERIAN ENTRAR EN LOS DASHBOARDS AUTOMATICAMENTE.»"""

    def meeting(self, country, day):
        (self.tmp / "data/manual/cb_meetings.csv").write_text(MEETINGS + "%s,%s,x,,\n" % (country, day))

    def test_boe_cut_enters_the_same_day_without_approval(self):
        self.meeting("GB", "2026-12-24")
        self.clock(NOW.replace(hour=13))
        self.pages["bankofengland"] = (200, BOE.replace("4%", "3.75%"))
        rc, checks = self.run_check()
        c = checks["GB_POLICY.csv"]
        self.assertEqual((rc, c["result"], c["rate"], c["effective_on_or_before"]), (0, "CHANGED", 3.75, "2026-12-24"))
        self.assertEqual(self.auto(), [("GB", "2026-12-24", 3.75)])
        self.assertEqual(self.last("GB_POLICY.csv"), ("20261224", 3.75))
        self.assertEqual(dict(PD.read_published(str(self.tmp / "data/GB_POLICY.csv")))["20261223"], 4.0)
        item = self.health("GB_POLICY.csv", NOW.replace(hour=14))
        self.assertEqual((item["status"], item["state"]), ("CURRENT", "VERIFIED_POLICY"))
        self.clock(NOW)
        rc, checks = self.run_check()
        self.assertEqual((rc, checks["GB_POLICY.csv"]["result"], len(self.auto())), (0, "MATCH", 1))

    def test_boj_hike_announced_enters_on_its_effective_day(self):
        self.meeting("JP", "2026-12-24")
        self.pages["boj.or.jp"] = (200, BOJ.replace("1.5 %", "1.75 %").replace("December 21, 2026", "December 28, 2026"))
        rc, checks = self.run_check()
        self.assertEqual((rc, checks["JP_POLICY.csv"]["result"]), (0, "ANNOUNCED"))
        self.assertEqual(self.auto(), [("JP", "2026-12-28", 1.75)])
        self.assertEqual(self.last("JP_POLICY.csv")[1], 1.5, "todavía no es efectivo")
        self.clock(datetime(2026, 12, 28, 3, 20, tzinfo=timezone.utc))
        checks = self.run_check()[1]
        self.assertEqual((checks["JP_POLICY.csv"]["result"], checks["JP_POLICY.csv"]["rate"]), ("MATCH", 1.75))
        self.assertEqual(self.last("JP_POLICY.csv"), ("20261228", 1.75))
        self.assertEqual(self.health("JP_POLICY.csv", datetime(2026, 12, 28, 4, tzinfo=timezone.utc))["status"], "CURRENT")

    def test_rba_next_day_row_is_taken_and_applied_next_day(self):
        self.meeting("AU", "2026-12-24")
        self.pages["rba.gov.au"] = (200, RBA_AHEAD.replace("10 Feb 2027", "25 Dec 2026"))
        self.run_check()
        self.assertEqual(self.auto(), [("AU", "2026-12-25", 5.10)])
        self.assertEqual(self.last("AU_POLICY.csv")[1], 4.85)
        self.clock(NOW + timedelta(days=1))
        self.run_check()
        self.assertEqual(self.last("AU_POLICY.csv"), ("20261225", 5.10))

    def test_snb_and_rbnz_wait_until_their_table_can_show_the_meeting(self):
        (self.tmp / "data/manual/cb_meetings.csv").write_text(MEETINGS + "CH,2026-12-24,x,,\nNZ,2026-12-24,x,,\n")
        checks = self.run_check()[1]
        self.assertEqual({checks[n]["result"] for n in ("CH_POLICY.csv", "NZD_OCR.csv")}, {"WAIT_DECISION"})
        for n in ("CH_POLICY.csv", "NZD_OCR.csv"):
            self.assertEqual((self.health(n)["status"], self.health(n)["state"]), ("PENDING", "WAIT_DECISION"))
        self.clock(NOW + timedelta(days=4))
        self.pages["snb.ch"] = (200, SNB + "<title>CH: 0.25 SNBLZ 2026-12-28 SNB x</title><title>CH: 0.25 SNBLZ 2026-12-25 SNB x</title>")
        (self.tmp / "data/NZD_OCR_RBNZ.csv").write_text("Date,Value\n2026-12-23,3.0\n2026-12-24,3.0\n2026-12-28,3.25\n")
        checks = self.run_check()[1]
        self.assertEqual({checks[n]["result"] for n in ("CH_POLICY.csv", "NZD_OCR.csv")}, {"CHANGED"})
        self.assertEqual(self.auto(), [("CH", "2026-12-25", 0.25), ("NZ", "2026-12-28", 3.25)])
        self.assertEqual(self.last("CH_POLICY.csv"), ("20261228", 0.25))
        self.assertEqual(self.last("NZD_OCR.csv"), ("20261228", 3.25))

    def test_unusual_change_enters_alone_after_a_second_reading(self):
        self.pages["bankofengland"] = (200, BOE.replace("4%", "3.75%"))        # sin reunión: movimiento de urgencia
        checks = self.run_check()[1]
        self.assertEqual((checks["GB_POLICY.csv"]["result"], self.auto()), ("CONFIRMING", []))
        self.clock(NOW + timedelta(minutes=5))
        self.assertEqual(self.run_check()[1]["GB_POLICY.csv"]["result"], "CONFIRMING")
        self.clock(NOW + timedelta(hours=2))
        checks = self.run_check()[1]
        self.assertEqual((checks["GB_POLICY.csv"]["result"], self.last("GB_POLICY.csv")[1]), ("CHANGED", 3.75))

    def test_a_single_wrong_reading_never_enters(self):
        self.run_check()
        self.clock(NOW + timedelta(hours=2))
        self.pages["bankofengland"] = (200, BOE.replace("4%", "3.6%"))
        self.run_check()
        self.assertEqual(self.health("GB_POLICY.csv", NOW + timedelta(hours=3))["status"], "PENDING")
        self.clock(NOW + timedelta(hours=4))
        self.pages["bankofengland"] = (200, BOE)
        checks = self.run_check()[1]
        self.assertEqual((checks["GB_POLICY.csv"]["result"], self.auto()), ("MATCH", []))
        self.assertNotIn("seen", checks["GB_POLICY.csv"])
        self.assertEqual(self.last("GB_POLICY.csv")[1], 4.0)

    def test_big_move_reaches_the_series_with_two_readings(self):
        self.meeting("GB", "2026-12-24")
        self.pages["bankofengland"] = (200, BOE.replace("4%", "3%"))
        for h in (0, 2, 4):
            self.clock(NOW + timedelta(hours=h))
            self.run_check()
        self.assertEqual(self.auto(), [("GB", "2026-12-24", 3.0)])
        self.assertEqual(self.last("GB_POLICY.csv")[1], 3.0)

    def test_bis_fetchers_use_the_automatic_change(self):
        self.meeting("JP", "2026-12-24")
        self.pages["boj.or.jp"] = (200, BOJ.replace("1.5 %", "1.75 %").replace("December 21, 2026", "December 24, 2026"))
        self.run_check()
        rows, added, _ = PD.apply([("20261218", 1.5)], "JP", PD.load(str(self.tmp)), date(2026, 12, 24))
        self.assertEqual((rows[-1], rows[-2]), (("20261224", 1.75), ("20261223", 1.5)))


class Calendar(Base):
    """«NO TODOS LOS DIAS CAMBIAN TIPO»: en intradía solo se mira lo que el calendario justifica."""

    def test_quiet_day_makes_no_intraday_query(self):
        self.run_check()
        before = {f: f.read_bytes() for f in (self.tmp / "data/_ingest").rglob("*") if f.is_file()}
        self.asked.clear()
        self.clock(NOW + timedelta(hours=6))
        self.assertEqual(self.run_check(intraday=True)[0], 0)
        self.assertEqual(self.asked, [])
        self.assertEqual(before, {f: f.read_bytes() for f in (self.tmp / "data/_ingest").rglob("*") if f.is_file()})

    def test_meeting_day_asks_only_that_bank_and_takes_the_change(self):
        first = self.run_check()[1]
        (self.tmp / "data/manual/cb_meetings.csv").write_text(MEETINGS + "GB,2026-12-28,x,,\n")
        self.asked.clear()
        self.clock(datetime(2026, 12, 28, 13, 20, tzinfo=timezone.utc))
        self.pages["bankofengland"] = (200, BOE.replace("4%", "3.75%"))
        checks = self.run_check(intraday=True)[1]
        self.assertEqual(self.asked, [P.URLS["GB_POLICY.csv"]])
        self.assertEqual((checks["GB_POLICY.csv"]["result"], self.last("GB_POLICY.csv")), ("CHANGED", ("20261228", 3.75)))
        self.assertEqual(checks["JP_POLICY.csv"], first["JP_POLICY.csv"])
        self.asked.clear()
        self.clock(datetime(2026, 12, 28, 15, 50, tzinfo=timezone.utc))
        self.run_check(intraday=True)
        self.assertEqual(self.asked, [], "ya ha entrado: no se vuelve a preguntar")

    def test_window_and_open_issues(self):
        ok = {"result": "MATCH", "checked_at": "2026-12-24T21:40:00Z"}
        d = date(2027, 1, 22)
        self.assertEqual([P.due(ok, [d], d + timedelta(days=n)) for n in (-1, 0, 3, 4)], [False, True, True, False])
        for r in ("UNREADABLE", "CONFIRMING", "ANNOUNCED", "WAIT_DECISION"):
            self.assertTrue(P.due(dict(ok, result=r), [], d))


class NoRenewal(Base):
    def assert_warns(self, name):
        rec = json.loads((self.tmp / "data/_ingest/latest/actions__policy_daily_check.json").read_text())
        self.assertTrue(any(name in e["detail"] for e in rec["errors"]), rec["errors"])

    def test_moved_meeting_warns_and_never_outlives_the_earlier_date(self):
        self.pages["bankofengland"] = (200, BOE.replace("4 February 2027", "29 December 2026"))
        c = self.run_check()[1]["GB_POLICY.csv"]
        self.assertEqual((c["result"], c["expires_at"]), ("MATCH", "2026-12-29T00:00:00Z"))
        self.assert_warns("GB_POLICY.csv")

    def test_silent_site_never_extends_and_warns_at_the_second_failure(self):
        first = self.run_check()[1]["CH_POLICY.csv"]
        self.pages["snb.ch"] = (403, "blocked")
        self.clock(NOW + timedelta(hours=3))
        rc, checks = self.run_check()
        self.assertEqual((rc, checks["CH_POLICY.csv"]["result"], checks["CH_POLICY.csv"]["fails"]), (0, "UNREADABLE", 1))
        self.clock(NOW + timedelta(days=2))
        rc, checks = self.run_check()
        self.assertEqual((rc, checks["CH_POLICY.csv"]["fails"]), (1, 2))
        self.assertEqual(checks["CH_POLICY.csv"]["expires_at"], first["expires_at"])
        self.assert_warns("CH_POLICY.csv")
        self.assertEqual(self.health("CH_POLICY.csv", NOW + timedelta(days=3))["status"], "CURRENT")
        self.assertEqual(self.health("CH_POLICY.csv", NOW + timedelta(days=8))["state"], "EVIDENCE_EXPIRED")

    def test_redesigned_page_is_unreadable_not_a_match(self):
        for host in list(self.pages):
            self.pages[host] = (200, "<html><body>Welcome 4% 1.5 % 4.85</body></html>")
        checks = self.run_check()[1]
        self.assertEqual({n: c["result"] for n, c in checks.items() if n != "NZD_OCR.csv"},
                         dict.fromkeys(["GB_POLICY.csv", "JP_POLICY.csv", "CH_POLICY.csv", "AU_POLICY.csv"], "UNREADABLE"))
        self.assertEqual(self.auto(), [])

    def test_late_rbnz_table_does_not_renew(self):
        (self.tmp / "data/NZD_OCR_RBNZ.csv").write_text("Date,Value\n2026-12-10,3.0\n")
        self.assertEqual(self.run_check()[1]["NZD_OCR.csv"]["result"], "UNREADABLE")

    def test_newer_note_wins_over_an_older_reading(self):
        self.run_check()
        self.note["policies"]["GB_POLICY.csv"].update(rate=3.75, effective_on_or_before="2026-12-23")
        pol = HE.with_daily_checks(self.note["policies"], json.loads((self.tmp / P.STATE_REL).read_text()))
        self.assertEqual(pol["GB_POLICY.csv"], self.note["policies"]["GB_POLICY.csv"])


class Parsers(unittest.TestCase):
    def test_values(self):
        d = date(2026, 12, 24)
        self.assertEqual(P.parse_rba(RBA, d)["rate"], 4.85)
        self.assertEqual(P.parse_rba(RBA_AHEAD, d)["effective"], date(2026, 11, 4))
        self.assertEqual(P.parse_rba(RBA_AHEAD, date(2027, 2, 10))["rate"], 5.10)
        self.assertEqual((P.parse_boj(BOJ, d)["rate"], P.parse_boj(BOJ, d)["next"]), (1.5, date(2027, 1, 22)))
        self.assertEqual(P.parse_boj(BOJ.replace("January 21 and 22", "April 30 and May 1"), d)["next"], date(2027, 5, 1))
        self.assertEqual(P.parse_snb(SNB, d)["rate"], 0.0)
        self.assertEqual(P.parse_snb("<title>CH: -0.25 SNBLZ 2026-12-24 SNB x</title>", d)["rate"], -0.25)
        with self.assertRaises(P.CheckError):
            P.parse_snb(SNB, date(2027, 1, 15))


class Wiring(unittest.TestCase):
    def test_it_runs_before_the_policy_series_daily_and_by_calendar_intraday(self):
        t = (ROOT / ".github/workflows/daily_update.yml").read_text(encoding="utf-8")
        i = t.index("python scripts/policy_daily_check.py")
        self.assertLess(i, t.index("scripts/fetch_bis_ocr.py"))
        intraday = (ROOT / ".github/workflows/intraday_fetch.yml").read_text(encoding="utf-8")
        self.assertLess(intraday.index("python scripts/policy_daily_check.py --intraday"), intraday.index("python scripts/dashboard_alerts.py"))
        self.assertLess(i, t.index("g8step.py --ledger daily"))
        self.assertLess(i, t.index("- name: Ingest watch"))
        with (ROOT / "sources/ingest_inventory.csv").open(encoding="utf-8") as fh:
            self.assertIn("scripts/policy_daily_check.py", [r["script"] for r in csv.DictReader(fh)])
        self.assertIn("with_daily_checks", (ROOT / "scripts/health_monitor.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
