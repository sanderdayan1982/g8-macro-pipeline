"""v2.10.1 · plazo vendido en cada subasta, calendario del repo y fechas de la clasificación (auditoría de la v2.10.0, 25-dic-2026)."""
import json
import subprocess
import sys
import unittest
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import fetch_us_demand as F  # noqa: E402
from g8common import schedule as SC  # noqa: E402

FIX = json.dumps(str(ROOT / "tests/fixtures/us_demand_20261225.json"))


def node(js, expr):
    return json.loads(subprocess.check_output(["node", "-e", "const M=require(%s),d=require(%s);console.log(JSON.stringify(%s))" % (json.dumps(str(ROOT / js)), FIX, expr)], text=True))


class Term(unittest.TestCase):
    def test_the_maturity_sold_that_day_wins_over_the_one_at_birth(self):
        t = lambda now, born: F.offered_term({"securityTerm": now, "originalSecurityTerm": born})
        self.assertEqual((t("2-Year", "5-Year"), t("5-Year", "7-Year"), t("9-Year 10-Month", "10-Year"), t("29-Year 11-Month", "30-Year"), t("", "3-Year")),
                         ("2-Year", "5-Year", "10-Year", "30-Year", "3-Year"))

    def test_history_has_each_auction_once_and_in_its_maturity(self):
        a = F.read_csv(ROOT / "data/flows/US_AUCTIONS.csv", F.A_COLS)
        self.assertEqual(max(Counter((r[0], r[2]) for r in a).values()), 1)
        by = {(r[0], r[2]): r[1] for r in a}
        self.assertEqual((by[("2026-01-26", "91282CGH8")], by[("2026-01-27", "91282CPW5")], by[("2025-02-25", "91282CGQ8")]), ("2-Year", "5-Year", "5-Year"))


class Clock(unittest.TestCase):
    def test_next_repo_day_skips_the_weekend_and_christmas(self):
        cals = SC.load_calendars()
        self.assertEqual(F.repo_due("2026-12-23", cals), "2026-12-28T13:00:00Z")
        self.assertEqual(F.repo_due("2026-12-15", cals), "2026-12-17T13:00:00Z")

    def test_an_ordinary_week_is_caught_in_two_days_and_christmas_is_not_a_fault(self):
        late = lambda as_of, due, now: sum("repo" in x for x in node("docs/js/us-demand.js", "M.late(Object.assign({},d,{repo:Object.assign({},d.repo,{as_of:'%s'}),repo_next_due_utc:'%s'}),Date.parse('%s'))" % (as_of, due, now)))
        self.assertEqual(late("2026-12-15", "2026-12-17T13:00:00Z", "2026-12-17T23:00:00Z"), 0)
        self.assertEqual(late("2026-12-15", "2026-12-17T13:00:00Z", "2026-12-18T14:00:00Z"), 1)
        self.assertEqual(late("2026-12-23", "2026-12-28T13:00:00Z", "2026-12-28T12:00:00Z"), 0)


class Words(unittest.TestCase):
    def test_auctions_newer_than_the_dealers_week_are_named(self):
        h = node("docs/js/us-demand.js", "M.render(d,Date.parse('2026-12-25T12:00:00Z'))")
        self.assertIn("Later auctions (20Y of 12-22) are not in them yet", h)
        self.assertIn("plus half of the ties", h)
        self.assertIn("volume-weighted median", h)
        self.assertNotIn("the rise comes from rates or growth", h)

    def test_a_borrowed_date_carries_its_mark(self):
        d1 = date(2026, 12, 23)
        s = lambda skip: {"series": [{"d": (d1 - timedelta(days=i)).isoformat(), "v": 3.0} for i in range(60) if i != skip][::-1]}
        d = {c: {k: s(7 if c == "JPY" else -1) for k in ("nom", "rny", "real", "tp", "be")} for c in ("USD", "EUR", "JPY", "GBP", "CAD", "AUD", "NZD", "CHF")}
        r = json.loads(subprocess.check_output(["node", "-e", "const M=require(%s);console.log(JSON.stringify(M.ladder(%s,'nom','1W').rows))" % (json.dumps(str(ROOT / "docs/js/rank.js")), json.dumps(d))], text=True))
        self.assertEqual({x["c"]: x["used"] for x in r if x["moved"]}, {"JPY": "12-15 → 12-23"})


if __name__ == "__main__":
    unittest.main()
