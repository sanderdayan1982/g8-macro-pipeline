"""t466u C2: CHF_CURVE_METH_BREAK.json deja de salir UNKNOWN/NO_OBS_DATE.

El fichero es una marca de metodologia, no una serie, pero trae su ultima observacion diaria de SNB1A en
`last_snb1a_daily_date`. El registro de frescura ya admite `date_key` para ficheros JSON (USD_FACTOR.json,
S01B.json, pos_g8_cot.json): solo faltaba declararlo en sources/freshness_outputs.csv.
Test nuevo. No se edita ningun test existente.
"""
import json
import os
import sys
import unittest
from datetime import date, datetime, timezone

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "scripts", "tools"))
from g8common import freshness as FR  # noqa: E402
import freshness_report as FRR  # noqa: E402

RULES, PARAMS, OUTPUTS, CALS = FR.load_config(ROOT)
OUT = {o["file"]: o for o in OUTPUTS}
UTC = timezone.utc
BREAK = "CHF_CURVE_METH_BREAK.json"
SIBLING = "CHF_SPOT_1Y_DAILY.csv"
KEY = "last_snb1a_daily_date"


def T(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%MZ").replace(tzinfo=UTC)


def ev(file, now, have):
    o = OUT[file]
    return FR.evaluate(o, RULES[o["rule_id"]], PARAMS[o["rule_id"]], CALS, now, have)


def marker(day):
    return json.dumps({"id": "CHF_CURVE_SNB1A_DAILY_2026", "marked": True, KEY: day,
                       "publishing_date": "2026-12-02 08:31"}).encode("utf-8")


class _Src:
    def __init__(self, data):
        self._data = data

    def read(self, _name):
        return self._data


class MethBreakDateKey(unittest.TestCase):
    def test_row_declares_date_key_and_keeps_daily_snb1a_rule(self):
        o = OUT[BREAK]
        self.assertEqual(o["date_key"], KEY)
        self.assertEqual(o["rule_id"], "CHF_SPOT_SNB1A")
        self.assertEqual(o["calendar"], "CH")
        self.assertEqual(OUT[SIBLING]["rule_id"], "CHF_SPOT_SNB1A")
        self.assertEqual(OUT[SIBLING]["date_key"], "")

    def test_date_is_read_from_the_marker(self):
        self.assertEqual(FR.obs_dates_from_bytes(marker("2026-12-01"), KEY), {date(2026, 12, 1)})
        self.assertEqual(FRR._have_dates(_Src(marker("2026-12-01")), OUT[BREAK], None), {date(2026, 12, 1)})

    def test_without_the_key_the_marker_has_no_readable_date(self):
        self.assertEqual(FR.obs_dates_from_bytes(marker("2026-12-01"), ""), set())
        res = ev(BREAK, T("2026-12-03T12:00Z"), set())
        self.assertEqual(res["state"], "NO_OBS_DATE")

    def test_marker_is_judged_like_the_daily_snb1a_files(self):
        for now, have in (("2026-12-03T12:00Z", date(2026, 12, 2)),
                          ("2026-12-03T05:00Z", date(2026, 12, 1)),
                          ("2026-12-07T12:00Z", date(2026, 12, 1))):
            with self.subTest(now=now, have=have.isoformat()):
                got = ev(BREAK, T(now), {have})
                want = ev(SIBLING, T(now), {have})
                self.assertNotEqual(got["state"], "NO_OBS_DATE")
                self.assertEqual(got["state"], want["state"])
                self.assertEqual(got.get("expected_obs"), want.get("expected_obs"))

    def test_malformed_marker_is_not_certified(self):
        self.assertEqual(FR.obs_dates_from_bytes(b"{not json", KEY), set())
        self.assertEqual(FR.obs_dates_from_bytes(json.dumps({KEY: "n/a"}).encode(), KEY), set())


if __name__ == "__main__":
    unittest.main()
