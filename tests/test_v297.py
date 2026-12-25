"""v2.9.7 (25-dic-2026): docs/actas/ACTA_V297.md. Sin red."""
import io
import json
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import acm_g8  # noqa: E402

HTML = (ROOT / "docs/index.html").read_text(encoding="utf-8")


def js(a, b, expr, pre=""):
    i = HTML.index(a)
    code = pre + HTML[i:HTML.index(b, i)] + "\nconsole.log(JSON.stringify(%s))" % expr
    r = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=30)
    if r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


def treasury(days, y5, y10):
    return "Date,\"5 Yr\",\"10 Yr\"\n" + "\n".join("%s,%s,%s" % (d.strftime("%m/%d/%Y"), a, b) for d, a, b in zip(days, y5, y10)) + "\n"


class TreasuryTail(unittest.TestCase):
    def setUp(self):
        self.days = pd.bdate_range("2026-12-08", "2026-12-24")
        self.y5 = np.round(np.linspace(4.7, 4.86, len(self.days)), 2)
        self.y10 = np.round(np.linspace(4.9, 5.04, len(self.days)), 2)
        self.cols = {5: pd.Series(self.y5[:-2], self.days[:-2]), 10: pd.Series(self.y10[:-2], self.days[:-2]), 2: pd.Series(self.y5, self.days)}

    def go(self, text, ccy="USD"):
        with patch.object(acm_g8, "_http_get", (lambda *a, **k: text) if isinstance(text, str) else text), redirect_stdout(io.StringIO()) as out:
            return acm_g8.treasury_tail(ccy, self.cols, today="2026-12-25"), out.getvalue()

    def test_adds_only_the_days_fred_does_not_have(self):
        got, _ = self.go(treasury(self.days, self.y5, self.y10))
        self.assertEqual([d.day for d in got[10].index[-2:]], [23, 24])
        self.assertEqual(got[10].iloc[-1], 5.04)
        pd.testing.assert_series_equal(got[10].iloc[:-2], self.cols[10], check_freq=False, check_names=False)
        self.assertIs(got[2], self.cols[2])

    def test_a_different_curve_or_a_failure_leaves_fred_alone(self):
        def down(*a, **k):
            raise OSError("no answer")
        for bad in (treasury(self.days, self.y5, self.y10 + 0.05), "<html>maintenance</html>", down):
            got, out = self.go(bad)
            self.assertIs(got, self.cols)
            self.assertIn("FRED only", out)

    def test_a_day_with_one_tenor_missing_is_not_added(self):
        got, _ = self.go(treasury(self.days, self.y5, list(self.y10[:-1]) + [""]))
        self.assertEqual(got[10].index[-1].day, 23)
        self.assertEqual(got[5].index[-1].day, 23)

    def test_other_currencies_are_not_touched(self):
        got, out = self.go("", "CAD")
        self.assertIs(got, self.cols)
        self.assertEqual(out, "")


class Page(unittest.TestCase):
    def test_brief_shows_the_estimate_with_est_and_the_last_official_value(self):
        x = js("function briefEstCells(e) {", "window.g8BriefEst", "briefEstCells({nom:{v:5.118,date:'2026-12-24',off:5.04,offDate:'2026-12-17'},tpz:{v:-0.8,date:'2026-12-24',off:-1.84,offDate:'2026-12-04'}})")
        self.assertEqual([c["col"] for c in x], [1, 5])
        self.assertTrue(x[0]["html"].startswith("5.12") and "EST" in x[0]["html"])
        self.assertIn("5.04 of 2026-12-17", x[0]["title"])
        self.assertEqual(x[1]["cls"], "")
        self.assertEqual(js("function briefEstCells(e) {", "window.g8BriefEst", "briefEstCells(undefined)"), [])

    def test_columns_of_the_brief_are_the_ones_replaced(self):
        i = HTML.index('<table class="book"><thead><tr>')
        self.assertTrue(HTML[i:].startswith('<table class="book"><thead><tr><th>CCY</th><th>NOM 10Y</th><th>REAL</th><th>BE</th><th>TP</th><th>TP z</th>'))

    def test_a_spread_with_an_older_dollar_leg_says_so(self):
        f = lambda a, u: js("function lastLegDate(leg) {", "/* ── formatting", "spreadDateTag({series:[{d:'%s',v:1}]},{series:[{d:'%s',v:1}]})" % (a, u), "function isoNorm(d){return String(d)}\n")
        self.assertIn("12-23 · USD 12-22<", f("2026-12-23", "2026-12-22"))
        self.assertNotIn("both legs on that date", f("2026-12-23", "2026-12-22"))
        self.assertNotIn("USD 12", f("2026-12-22", "2026-12-23").split(">")[1])
        self.assertIn("spread-late", f("2026-12-24", "2026-12-21"))


if __name__ == "__main__":
    unittest.main()
