"""v2.9.9 · §08 quién compra la deuda de EE. UU. (orden de Sander, 25-dic-2026)."""
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import fetch_us_demand as F  # noqa: E402

JS = ROOT / "docs/js/us-demand.js"


def raw(day="2026-12-08", **k):
    r = {"originalSecurityTerm": "10-Year", "competitiveAuctionCloseDate": day + "T00:00:00", "cusip": "X", "reopening": "No",
         "offeringAmount": "39000000000", "highYield": "4.977", "bidToCoverRatio": "2.64", "indirectBiddersCompetitiveParAwarded": "70",
         "directBiddersCompetitiveParAwarded": "20", "primaryDealersCompetitiveParAwarded": "10", "inflationProtected": "No", "floatingRate": "No"}
    r.update(k)
    return r


def row(day, btc, dealer, tenor="10-Year"):
    return [day, tenor, "X" + day, "N", "39.000", "4.9", str(btc), "70", str(30 - dealer), str(dealer)]


class Collector(unittest.TestCase):
    def test_shares_add_up_and_size_is_in_billions(self):
        r = list(F.parse_auctions([raw()]).values())[0]
        self.assertEqual(r[4], "39.000")
        self.assertAlmostEqual(sum(float(x) for x in r[7:10]), 100, places=1)

    def test_tips_frn_and_unfinished_auctions_stay_out(self):
        self.assertEqual(F.parse_auctions([raw(inflationProtected="Yes"), raw(floatingRate="Yes"), raw(bidToCoverRatio=""),
                                           raw(primaryDealersCompetitiveParAwarded=None), raw(originalSecurityTerm="13-Week")]), {})

    def test_dealer_star_is_not_a_zero(self):
        self.assertEqual(F.parse_dealers({"pd": {"timeseries": [{"asofdate": "2026-12-16", "value": "*"}, {"asofdate": "2026-12-09", "value": "5"}]}}), {"2026-12-09": 5.0})

    def test_view_needs_twelve_previous_auctions_and_both_signs(self):
        base = [row("2025-%02d-08" % m, 2.5, 10) for m in range(1, 13)]
        v = lambda b, d, h=base: F.auction_view(h + [row("2026-01-08", b, d)])[0]["view"]
        self.assertEqual((v(2.6, 9), v(2.4, 11), v(2.6, 11), v(2.4, 9), v(2.6, 9, base[1:])), ("STRONGER", "WEAKER", "MIXED", "MIXED", None))

    def test_missing_week_leaves_the_change_empty(self):
        v = F.dealer_view([["2026-12-02"] + [1000.0] * 7, ["2026-12-16"] + [3000.0] * 7])
        t = v["rows"][-1]
        self.assertEqual((t["net_bn"], t["chg1w_bn"], t["pctile"]), (21.0, None, None))
        self.assertEqual(v["next_due_utc"], "2026-12-31T21:15:00Z")

    def test_an_announced_auction_without_result_is_reported_once_it_is_past(self):
        doc = {"next_auctions": [{"date": "2026-12-28", "tenor": "2-Year"}]}
        self.assertEqual(F.missing_results(doc, [], "2026-12-28"), [])
        self.assertEqual(F.missing_results(doc, [], "2026-12-29"), [("2026-12-28", "2-Year")])
        self.assertEqual(F.missing_results(doc, [row("2026-12-28", 2.6, 9, "2-Year")], "2026-12-29"), [])


class RepoTail(unittest.TestCase):
    def day(self, d="2026-12-23", **k):
        x = {"effectiveDate": d, "type": "SOFR", "percentRate": 4.19, "percentPercentile75": 4.25, "percentPercentile99": 4.27, "volumeInBillions": 3241}
        x.update(k)
        return x

    def test_a_day_without_its_percentiles_is_skipped(self):
        got = F.parse_repo({"refRates": [self.day(), self.day("2026-12-22", percentPercentile99=None), self.day("2026-12-21", type="BGCR")]})
        self.assertEqual(got, {"2026-12-23": ["2026-12-23", "4.19", "4.25", "4.27", "3241"]})

    def test_tail_change_high_and_place(self):
        rows = [["2026-%03d" % i, "4.00", "4.05", "4.%02d" % (8 if i != 150 else 40), "3000"] for i in range(200)] + [["2026-999", "4.00", "4.05", "4.12", "3000"]]
        v = F.repo_view(rows)
        self.assertEqual((v["tail_bp"], v["chg1w_bp"], v["high1m_bp"], v["high1y_bp"], v["high1y_date"], v["pctile"]), (12, 4, 12, 40, "2026-150", 100))      # 199 de 200 = 99,5
        self.assertIsNone(F.repo_view(rows[-50:])["pctile"])
        self.assertEqual(F.repo_view([]), {"as_of": None})


class Published(unittest.TestCase):
    def test_the_json_matches_the_history(self):
        d = json.loads((ROOT / "data/flows/US_DEMAND.json").read_text(encoding="utf-8"))
        a = F.read_csv(ROOT / "data/flows/US_AUCTIONS.csv", F.A_COLS)
        w = [[r[0]] + [float(x) for x in r[1:]] for r in F.read_csv(ROOT / "data/flows/US_DEALERS.csv", F.D_COLS)]
        self.assertGreater(len(a), 300)
        self.assertGreater(len(w), 200)
        self.assertEqual(d["auctions"], json.loads(json.dumps(F.auction_view(a))))
        self.assertEqual(d["dealers"], json.loads(json.dumps(F.dealer_view(w))))
        self.assertEqual(d["repo"], json.loads(json.dumps(F.repo_view(F.read_csv(ROOT / "data/flows/US_REPO_TAIL.csv", F.R_COLS)))))

    def test_the_daily_job_runs_it_and_no_engine_reads_it(self):
        self.assertIn("scripts/fetch_us_demand.py", (ROOT / ".github/workflows/daily_update.yml").read_text(encoding="utf-8"))
        for n in ("s01b.py", "acm_g8.py", "usd_factor.py", "dashboard_alerts.py", "argos_rates.py"):
            self.assertNotIn("US_DEMAND", (ROOT / "scripts" / n).read_text(encoding="utf-8"))


class Page(unittest.TestCase):
    def node(self, expr):
        return json.loads(subprocess.check_output(["node", "-e", "const M=require(%s),d=require(%s);console.log(JSON.stringify(%s))" % (
            json.dumps(str(JS)), json.dumps(str(ROOT / "tests/fixtures/us_demand_20261225.json")), expr)], text=True))

    def test_paints_every_row_without_broken_numbers(self):
        h = self.node("M.render(d,Date.parse('2026-12-25T12:00:00Z'))")
        self.assertEqual(len(re.findall(r"<tr[ >]", h)), 7 + 8 + 2 + 2)   # v2.10.0 · orden expresa de Sander 25-dic-2026 («ESTO PONLO»): entra la cola del repo (cabecera y fila)
        self.assertNotRegex(h, r"NaN|undefined|null")
        self.assertIn("UP TO DATE", h)

    def test_late_follows_each_calendar(self):
        self.assertEqual(self.node("M.late(d,Date.parse('2026-12-29T12:00:00Z'))"), [])
        # v2.10.0 · orden expresa de Sander 25-dic-2026 («ESTO PONLO»): la cola del repo añade su propio aviso; las subastas siguen siendo tres
        late = self.node("M.late(d,Date.parse('2026-12-31T23:00:00Z'))")
        self.assertEqual((sum("auction" in x for x in late), sum("repo tail" in x for x in late), len(late)), (3, 1, 4))
        self.assertTrue(any("dealer" in x for x in self.node("M.late(d,Date.parse('2027-01-03T12:00:00Z'))")))


if __name__ == "__main__":
    unittest.main()
