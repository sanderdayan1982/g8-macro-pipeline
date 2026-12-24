"""Causas de los avisos del 24-dic-2026 (orden de Sander: «ARREGLALO PERO INTENTA QUE CADA ARREGLO QUE HAGAS SEA PERMANENTE»).

R1 BCE: respuesta atrasada → una segunda consulta que solo añade fechas.   R2 corte del BIS en TODAS las pasadas.
R3 calendario del Bundesbank.   R4 Canadá 2Y a su hora.   R5 derivados: lo exigible, no lo adelantado; AUD sigue a su curva semanal.
R6 tres grupos (TO CHECK / WAITING / RETRY) iguales en la página y en el triage de ENZO.
"""
import csv
import json
import os
import re
import subprocess
import sys
import unittest
from datetime import date, datetime, timezone
from unittest import mock

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
for d in ("scripts", os.path.join("scripts", "tools")):
    sys.path.insert(0, os.path.join(ROOT, d))
import enzo_triage as T  # noqa: E402
import refresh_feeds as RF  # noqa: E402
from g8common import ecb_fresh as E  # noqa: E402
from g8common import freshness as FR  # noqa: E402
from g8common import schedule as SC  # noqa: E402

CALS = SC.load_calendars(ROOT)
NOW = datetime(2026, 12, 24, 13, 24, tzinfo=timezone.utc)
KEY = "B.U2.EUR.4F.G_N_A.SV_C_YM.{}"


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


def rows(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


class Http:
    def __init__(self, body="", error=None):
        self.body, self.error, self.urls = body, error, []

    def get(self, url, **kw):
        self.urls.append(url)
        if self.error:
            raise self.error
        return mock.Mock(text=self.body, raise_for_status=lambda: None)


def sdmx(*obs):
    return "KEY,TIME_PERIOD,OBS_VALUE,OBS_STATUS\n" + "".join("YC.%s,%s,%s,A\n" % (KEY.format(c), d, v) for c, d, v in obs)


class EcbSecondCheck(unittest.TestCase):
    GOT = {"SR_3M": [("20261221", 2.79), ("20261222", 2.78)], "SR_2Y": [("20261223", 2.9)]}

    def run_it(self, http, env="1", now=NOW, got=None):
        with mock.patch.dict(os.environ, {"G8_ECB_RECHECK": env}):
            return E.recheck(got or self.GOT, "YC", KEY, "12:00", http, now=now, cals=CALS)

    def test_only_the_late_tenor_is_asked_again_and_only_new_dates_enter(self):
        http = Http(sdmx(("SR_3M", "2026-12-22", 9.99), ("SR_3M", "2026-12-23", 2.793), ("SR_2Y", "2026-12-23", 9.99)))
        out = self.run_it(http)
        self.assertEqual(out["SR_3M"], self.GOT["SR_3M"] + [("20261223", 2.793)])     # el 22 no se corrige
        self.assertEqual(out["SR_2Y"], self.GOT["SR_2Y"])
        self.assertEqual(len(http.urls), 1)
        self.assertIn(KEY.format("SR_3M") + "?", http.urls[0])

    def test_no_request_when_current_or_not_enabled_or_before_publication(self):
        early = datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc)                    # 11:00 en Fráncfort: aún toca el 22
        fresh = {"SR_3M": [("20261222", 2.78)]}
        for kw in ({"env": "0"}, {"now": early, "got": fresh}, {"got": {"SR_2Y": self.GOT["SR_2Y"]}}):
            http = Http()
            self.run_it(http, **kw)
            self.assertEqual(http.urls, [], kw)

    def test_failure_or_garbage_keeps_the_first_answer(self):
        for http in (Http(error=OSError("503")), Http("<html>"), Http(sdmx(("SR_3M", "2026-12-23", "NaN")))):
            self.assertEqual(self.run_it(http), self.GOT)

    def test_due_date_skips_target_holidays(self):
        self.assertEqual(E.due_obs(datetime(2026, 12, 28, 9, tzinfo=timezone.utc), "08:00", CALS), "20261224")
        self.assertEqual(E.due_obs(datetime(2026, 12, 27, 9, tzinfo=timezone.utc), "08:00", CALS), "20261223")

    def test_the_address_changes_during_the_day(self):
        seen = set()
        for hour in (12, 13, 16, 21):
            http = Http(sdmx())
            self.run_it(http, now=NOW.replace(hour=hour))
            seen.update(http.urls)
        self.assertEqual(len(seen), 4)

    def test_both_fetchers_and_both_workflows_use_it_and_us_is_a_second_chance(self):
        for f in ("fetch_estr.py", "fetch_eur_bills.py"):
            self.assertIn("_ecb.recheck(", read("scripts/" + f))
        for w in ("daily_update.yml", "intraday_fetch.yml", "feed_recovery.yml"):
            self.assertRegex(read(".github/workflows/" + w), r"G8_ECB_RECHECK: '1'")
        us = [j[0] for j in RF.GROUPS["US"]]
        self.assertLess(us.index("eur_bills"), min(i for i, n in enumerate(us) if n.startswith("bis_")))


class Schedules(unittest.TestCase):
    def test_bis_breaker_in_every_workflow_that_runs_bis_steps(self):
        wf = os.path.join(ROOT, ".github", "workflows")
        for n in sorted(os.listdir(wf)):
            code = "\n".join(line for line in read(".github/workflows/" + n).splitlines() if not line.lstrip().startswith("#"))
            if re.search(r"fetch_bis_(policy|ocr)\.py|refresh_feeds\.py", code):
                self.assertIn("G8_BIS_BREAKER: '1'", code, n)

    def test_bundesbank_closed_days(self):
        cal = {r["file"]: r["calendar"] for r in rows("sources/freshness_outputs.csv")}
        for f in ("DE_10Y_PAR_DAILY.csv", "ES_DE_10Y_SPREAD_DAILY.csv"):
            self.assertFalse(SC.is_bd(CALS, cal[f], date(2026, 12, 24)), f)
            self.assertFalse(SC.is_bd(CALS, cal[f], date(2026, 12, 31)), f)
            self.assertTrue(SC.is_bd(CALS, cal[f], date(2026, 12, 23)), f)
        self.assertTrue(SC.is_bd(CALS, cal["ES_10Y_DAILY.csv"], date(2026, 12, 24)))       # el Banco de España sí publica

    def test_bundesbank_calendar_is_extended_with_the_others(self):
        have = {r["date"] for r in rows("sources/calendars.csv") if r["calendar"] == "BBK_PAR_CLOSED"}
        target = {r["date"][:4] for r in rows("sources/calendars.csv") if r["calendar"] == "TARGET"}
        for y in target:
            for md in ("12-24", "12-31"):
                self.assertTrue(date.fromisoformat("%s-%s" % (y, md)).weekday() > 4 or "%s-%s" % (y, md) in have, (y, md))

    def test_canada_2y_is_collected_in_the_pass_its_rule_names(self):
        rule = next(r for r in rows("sources/freshness_rules.csv") if r["rule_id"] == "CAD_CURVE_BONDS")
        self.assertIn("US", rule["query_groups"].split("|"))
        self.assertIn(("cad_2y", "fetch_cad_2y.py"), RF.GROUPS["US"])


class Derived(unittest.TestCase):
    def evaluate(self, fname, have, at_final, meta):
        rules, params, outputs, cals = FR.load_config(ROOT)
        o = next(x for x in outputs if x["file"] == fname)
        return FR.evaluate(o, rules[o["rule_id"]], params[o["rule_id"]], cals, datetime(2026, 12, 24, 17, 30, tzinfo=timezone.utc),
                           {date.fromisoformat(have)}, input_max_at=lambda f, t: at_final.get(f), input_meta=meta)

    def test_an_input_ahead_of_its_calendar_does_not_make_the_model_late(self):
        us = {"US_BILL_3M.csv": date(2026, 12, 23), "US_BILL_6M.csv": date(2026, 12, 23)}
        meta = {f: {"expected_obs": "2026-12-22"} for f in us}
        self.assertEqual(self.evaluate("ACM_G8_USD.csv", "2026-12-22", us, meta)["state"], "CURRENT")
        self.assertNotEqual(self.evaluate("ACM_G8_USD.csv", "2026-12-21", us, meta)["state"], "CURRENT")
        due = {f: {"expected_obs": "2026-12-23"} for f in us}
        self.assertNotEqual(self.evaluate("ACM_G8_USD.csv", "2026-12-22", us, due)["state"], "CURRENT")

    def test_aud_model_follows_its_weekly_curve(self):
        o = {r["file"]: r for r in rows("sources/freshness_outputs.csv")}["ACM_G8_AUD.csv"]
        self.assertIn("RY_G8_AUD.csv", (o["inputs"] + ";" + o["drivers"]).split(";"))
        reg = {r["feed_id"]: r for r in rows("sources/registry.csv")} if "feed_id" in rows("sources/registry.csv")[0] else {
            list(r.values())[0]: r for r in rows("sources/registry.csv")}
        self.assertEqual(reg["AUD_ACM"]["max_staleness_bd"], reg["AUD_RY"]["max_staleness_bd"])


class ThreeGroups(unittest.TestCase):
    CASES = {
        "one_day_asked": dict(state="OVERDUE", have_max="2026-12-22", expected_obs="2026-12-23", cause="CONSULTADA_SIN_NOVEDAD"),
        "over_weekend": dict(state="OVERDUE", have_max="2026-12-18", expected_obs="2026-12-21", cause="CONSULTADA_SIN_NOVEDAD"),
        "two_days": dict(state="OVERDUE", have_max="2026-12-21", expected_obs="2026-12-23", cause="CONSULTADA_SIN_NOVEDAD"),
        "not_asked": dict(state="OVERDUE", have_max="2026-12-22", expected_obs="2026-12-23", cause="EJECUTADA_CON_FALLO"),
        "failed": dict(state="OVERDUE", have_max="2026-12-22", expected_obs="2026-12-23", cause="CONSULTADA_SIN_NOVEDAD", flags=["LAST_FETCH_FAILED"]),
        "gap": dict(state="SOURCE_RANGE_GAP", status="SOURCE_GAP", have_max="2026-12-04", expected_obs="2026-12-17"),
        "no_dates": dict(state="OVERDUE", cause="CONSULTADA_SIN_NOVEDAD"),
        "retry": dict(state="CURRENT", have_max="2026-12-22", expected_obs="2026-12-22", flags=["LAST_FETCH_FAILED"]),
    }
    WAITING = ["one_day_asked", "over_weekend", "gap"]

    def test_page_and_triage_agree_and_nothing_disappears(self):
        issues = [dict({"file": k, "flags": []}, **v) for k, v in self.CASES.items()]
        js = read("docs/js/health.js")
        body = js[js.index("var ON_TIME"):js.index("function tr(x)")]
        out = json.loads(subprocess.check_output(["node", "-e", body + "\nvar g = split(" + json.dumps(issues) +
                         "); process.stdout.write(JSON.stringify([g.attention, g.waiting, g.retry].map(a => a.map(x => x.file))));"], text=True))
        self.assertEqual(out[1], self.WAITING)
        self.assertEqual(out[2], ["retry"])
        self.assertEqual(sorted(sum(out, [])), sorted(self.CASES))
        self.assertEqual([x["file"] for x in issues if T.is_waiting(x)], self.WAITING)

    def test_triage_tells_enzo_not_to_repair_a_wait(self):
        x = dict({"file": "A.csv", "flags": []}, **self.CASES["one_day_asked"])
        self.assertEqual(T.decide(x, set(), {})[0], "ESPERAR")
        self.assertEqual(T.decide(dict(x, have_max="2026-12-21"), set(), {})[0], "RELANZAR")


if __name__ == "__main__":
    unittest.main()
