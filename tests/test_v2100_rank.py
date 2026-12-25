"""v2.10.0 · clasificación de más fuerte a más débil en §01 y §01-b (orden de Sander, 25-dic-2026)."""
import json
import subprocess
import unittest
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "docs/js/rank.js"
HTML = (ROOT / "docs/index.html").read_text(encoding="utf-8")
CCYS = ["USD", "EUR", "JPY", "GBP", "CAD", "AUD", "NZD", "CHF"]


def series(step, last="2026-12-23", n=60, base=3.0):
    """Un dato por día natural; sube `step` pb en los últimos siete días."""
    d1 = date.fromisoformat(last)
    return {"series": [{"d": (d1 - timedelta(days=i)).isoformat(), "v": base + (step / 100 if i < 7 else 0)} for i in range(n)][::-1]}


def currency(nom, rny=0, real=0, tp=0, be=0, **k):
    return dict({"nom": series(nom), "rny": series(rny), "real": series(real), "tp": series(tp), "be": series(be)}, **k)


def node(expr, data):
    return json.loads(subprocess.check_output(["node", "-e", "const M=require(%s),d=%s;console.log(JSON.stringify(%s))" % (json.dumps(str(JS)), json.dumps(data), expr)], text=True))


class Ladder(unittest.TestCase):
    def test_sorted_from_strongest_to_weakest_against_the_other_seven(self):
        steps = [16, 8, 0, -8, 4, -4, 12, -28]
        r = node("M.ladder(d,'nom','1W')", {c: currency(s) for c, s in zip(CCYS, steps)})
        want = sorted(((s - (sum(steps) - s) / 7, c) for c, s in zip(CCYS, steps)), reverse=True)
        self.assertEqual([x["c"] for x in r["rows"]], [c for _, c in want])
        for x, (v, _) in zip(r["rows"], want):
            self.assertAlmostEqual(x["rel"], v, places=6)

    def test_one_end_date_for_everybody(self):
        d = {c: currency(0) for c in CCYS}
        d["USD"]["nom"] = series(10, "2026-12-24")
        self.assertEqual(node("M.ladder(d,'nom','1W')", d)["end"], "2026-12-23")

    def test_a_late_currency_stays_out_with_its_reason(self):
        d = {c: currency(0) for c in CCYS}
        d["AUD"]["nom"] = series(0, "2026-12-10")
        r = node("M.ladder(d,'nom','1W')", d)
        self.assertEqual((len(r["rows"]), r["end"]), (7, "2026-12-23"))
        self.assertEqual(r["out"], [{"c": "AUD", "why": "late, data to 12-10"}])

    def test_what_cannot_be_compared_is_not_ranked(self):
        d = {c: currency(0) for c in CCYS}
        d["CHF"]["cpiMonth"] = "2026-11"
        out = lambda k, w: [x["c"] for x in node("M.ladder(d,'%s','%s')" % (k, w), d)["out"]]
        self.assertEqual((out("real", "1W"), out("be", "1W"), out("nom", "1W")), (["CHF"], ["CHF"], []))
        self.assertEqual((sorted(out("real", "NOW")), sorted(out("be", "NOW"))), (["CHF", "GBP"], ["CHF", "GBP"]))

    def test_estimate_mark_goes_away_when_the_official_value_covers_the_date(self):
        d = {c: currency(0) for c in CCYS}
        d["GBP"]["est"] = d["AUD"]["est"] = {"rba": "2026-12-17"}
        d["GBP"]["official"] = {"nom": {"lastDate": "2026-12-23"}}
        r = {x["c"]: x["est"] for x in node("M.ladder(d,'nom','1W')", d)["rows"]}
        self.assertEqual((r["GBP"], r["AUD"], r["USD"]), (False, True, False))

    def test_too_few_currencies_gives_no_ranking(self):
        self.assertEqual(node("M.ladder(d,'nom','1W')", {c: currency(0) for c in CCYS[:5]})["rows"], [])


class Verdict(unittest.TestCase):
    def test_each_currency_falls_in_one_box(self):
        d = {c: currency(0) for c in CCYS}
        d["USD"] = currency(20, 20, 0)            # dos a favor, ninguno en contra
        d["JPY"] = currency(-20, -20, -20)        # tres en contra
        d["CAD"] = currency(20, 0, 20, tp=20)     # sube por prima
        d["EUR"] = currency(20, -20, 0)           # se contradicen
        v = node("M.verdict(M.COLS.map(c=>M.ladder(d,c[0],'1W')))", d)
        self.assertEqual((v["up"], v["down"], v["prem"]), (["USD"], ["JPY"], ["CAD"]))
        self.assertIn("EUR", v["mixed"])
        self.assertEqual(sorted(sum(v.values(), [])), sorted(CCYS))


class Page(unittest.TestCase):
    def test_paints_all_windows_without_broken_numbers(self):
        d = {c: currency(i * 3 - 10, i, -i, i, 0) for i, c in enumerate(CCYS)}
        for w in ("1W", "1M", "NOW"):
            h = node("M.html(d,'%s')" % w, d)
            self.assertNotRegex(h, r"NaN|undefined|null")
            self.assertEqual(h.count('class="rk-card"'), 5)

    def test_board_of_01b_sorts_currency_and_yield(self):
        rows = [{"c": "USD", "fxRel": -1, "yRel": 5, "est": {}, "side": "div"}, {"c": "EUR", "fxRel": 2, "yRel": -5, "est": {"yRel": True}, "side": "div"}, {"c": "CHF", "fxRel": None, "yRel": None, "est": {}, "side": "na"}]
        h = node("M.board(d,2,0.3)", rows)
        a, b = h.split("10Y YIELD, HIGHEST")
        self.assertLess(a.index("<b>EUR"), a.index("<b>USD"))
        self.assertLess(b.index("<b>USD"), b.index("<b>EUR"))
        self.assertEqual((h.count("CHF (no data)"), h.count(">EST<")), (2, 1))

    def test_a_fault_never_touches_the_matrix_and_no_engine_reads_it(self):
        self.assertIn("try { if (window.G8RANK) window.G8RANK.matrix(data); } catch (e)", HTML)
        self.assertLess(HTML.index('src="js/rank.js'), HTML.index('id="attr-rank"'))
        for p in (ROOT / "scripts").glob("*.py"):
            self.assertNotIn("attr-rank", p.read_text(encoding="utf-8"), p.name)


if __name__ == "__main__":
    unittest.main()
