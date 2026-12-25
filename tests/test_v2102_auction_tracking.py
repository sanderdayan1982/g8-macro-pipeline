"""v2.10.2 · una subasta anunciada no se olvida hasta que se cierra con una causa (reauditoría de la v2.10.1, 25-dic-2026)."""
import json
import subprocess
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import fetch_us_demand as F  # noqa: E402

PRE = "const M=require(%s),d=require(%s);" % (json.dumps(str(ROOT / "docs/js/us-demand.js")), json.dumps(str(ROOT / "tests/fixtures/us_demand_20261225.json")))


def node(expr):
    return json.loads(subprocess.check_output(["node", "-e", PRE + "console.log(JSON.stringify(%s))" % expr], text=True))


def ann(day, tenor, cusip=None):
    return {"date": day, "tenor": tenor, "size_bn": 69.0, "cusip": cusip or tenor}


def res(day, tenor, cusip=None):
    return [day, tenor, cusip or tenor, "N", "69.000", "4.7", "2.6", "60", "30", "10"]


def step(doc, listed, rows, today, both=True):
    return json.loads(json.dumps(F.follow(doc, listed, both, rows, today)))        # como si se volviera a leer del disco


def names(track, k):
    return [(x["date"][5:], x["tenor"][0]) for x in track[k]]


TWO, FIVE, SEVEN = ann("2026-12-28", "2-Year"), ann("2026-12-28", "5-Year"), ann("2026-12-29", "7-Year")
START = {"next_auctions": [TWO, FIVE, SEVEN]}


class Tracking(unittest.TestCase):
    def test_the_auditors_case_from_start_to_end(self):
        r5, r7, r2 = res("2026-12-28", "5-Year"), res("2026-12-29", "7-Year"), res("2026-12-28", "2-Year")
        a = step(START, [SEVEN], [r5], "2026-12-28")                        # el 28 las dos ya no están en el calendario y solo llega el 5 años
        self.assertEqual((names(a, "next_auctions"), names(a, "missing_results")), ([("12-28", "2"), ("12-29", "7")], []))
        b = step(a, [], [r5, r7], "2026-12-29")
        self.assertEqual((names(b, "next_auctions"), names(b, "missing_results")), ([], [("12-28", "2")]))
        c = step(b, [], [r5, r7, r2], "2026-12-30")
        self.assertEqual((c["next_auctions"], c["missing_results"]), ([], []))
        self.assertEqual(step(c, [], [r5, r7, r2], "2026-12-30"), c)         # repetir no añade nada
        self.assertEqual([(x["tenor"], x["why"]) for x in c["closed"]], [(t, "result received") for t in ("5-Year", "7-Year", "2-Year")])

    def test_it_stays_owed_with_no_expiry(self):
        a = START
        for day in ("2026-12-28", "2026-12-29", "2027-01-15", "2027-06-01"):
            a = step(a, [], [], day)
        self.assertEqual(len(a["missing_results"]), 3 - len(a["closed"]))
        self.assertIn(("12-28", "2"), names(a, "missing_results"))

    def test_withdrawn_only_when_both_lists_were_read(self):
        a = step(START, [TWO, FIVE], [], "2026-12-26", both=False)
        self.assertEqual((names(a, "withdrawn"), len(a["next_auctions"])), ([], 3))
        a = step(START, [TWO, FIVE], [], "2026-12-26")
        self.assertEqual((names(a, "withdrawn"), len(a["next_auctions"])), ([("12-29", "7")], 2))
        self.assertEqual(len(step(a, [TWO, FIVE, SEVEN], [], "2026-12-27")["next_auctions"]), 3)      # si vuelve al calendario, vuelve
        b = step(a, [], [res("2026-12-28", "2-Year"), res("2026-12-28", "5-Year")], "2026-12-30")
        self.assertEqual((b["missing_results"], b["withdrawn"], b["closed"][-1]["why"]), ([], [], "withdrawn by the Treasury"))

    def test_a_moved_auction_is_not_owed_and_a_monthly_reopening_is_not_a_move(self):
        a = step(START, [ann("2026-12-30", "2-Year"), FIVE, SEVEN], [], "2026-12-26")
        self.assertEqual((names(a, "next_auctions"), a["closed"][0]["why"]), ([("12-28", "5"), ("12-29", "7"), ("12-30", "2")], "moved to 2026-12-30"))
        ten = {"missing_results": [ann("2026-12-08", "10-Year", "R")]}
        b = step(ten, [ann("2027-01-12", "10-Year", "R")], [], "2027-01-08")
        self.assertEqual(names(b, "missing_results"), [("12-08", "1")])

    def test_the_treasury_result_list_alone_is_enough(self):
        raw = {"type": "Note", "securityTerm": "2-Year", "competitiveAuctionCloseDate": "2026-12-28T00:00:00", "cusip": "A", "bidToCoverRatio": "", "highYield": ""}
        self.assertEqual(F.parse_auctions([raw]), {})
        a = step({}, F.parse_upcoming([raw], "2026-10-23"), [], "2026-12-29")
        self.assertEqual(names(a, "missing_results"), [("12-28", "2")])

    def test_a_broken_date_never_enters_a_comparison(self):
        raw = {"type": "Note", "securityTerm": "2-Year", "competitiveAuctionCloseDate": "2026-13-40T00:00:00"}
        self.assertEqual((F.auction_day(raw), F.parse_upcoming([raw], "2026-12-01")), ("", []))


class History(unittest.TestCase):
    def test_every_maturity_was_sold_every_month(self):
        rows = F.read_csv(ROOT / "data/flows/US_AUCTIONS.csv", F.A_COLS)
        for t in F.TENORS:
            d = sorted(date.fromisoformat(r[0]) for r in rows if r[1] == t)
            self.assertLessEqual(max((b - a).days for a, b in zip(d, d[1:])), 45, t)


class Page(unittest.TestCase):
    def test_owed_waiting_and_withdrawn_are_told_apart(self):
        on = lambda now, **k: node("M.render(Object.assign({},d,%s),Date.parse('%s'))" % (json.dumps(k), now))
        h = on("2026-12-28T21:40:00Z", next_auctions=[TWO, SEVEN])
        self.assertIn("UP TO DATE</span> · waiting for the result: 2Y of 12-28</span>", h)
        h = on("2026-12-28T12:00:00Z", next_auctions=[TWO], withdrawn=[SEVEN])
        self.assertIn("withdrawn by the Treasury: 7Y of 12-29", h)
        late = node("M.late(Object.assign({},d,{next_auctions:[],missing_results:[%s]}),Date.parse('2026-12-29T12:00:00Z'))" % json.dumps(TWO))
        self.assertEqual(late, ["2-Year auction of 2026-12-28: result not received"])

    def test_a_maturity_with_no_auction_for_45_days_is_named(self):
        late = node("M.late(Object.assign({},d,{next_auctions:[]}),Date.parse('2027-01-08T12:00:00Z'))")
        self.assertIn("2-Year: no auction since 2026-11-23", late)

    def test_a_date_that_cannot_be_read_is_never_up_to_date(self):
        for bad in ("{next_auctions:[{date:'x',tenor:'2-Year'}]}", "{dealers:Object.assign({},d.dealers,{next_due_utc:'x'})}", "{repo_next_due_utc:'x'}"):
            self.assertEqual(sum("cannot be judged" in x for x in node("M.late(Object.assign({},d,%s),Date.parse('2026-12-25T12:00:00Z'))" % bad)), 1, bad)


if __name__ == "__main__":
    unittest.main()
