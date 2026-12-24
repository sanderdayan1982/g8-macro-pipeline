"""v2.9.3 · 24-dic-2026. Orden de Sander: «PORQUE TODAVIA HAY DATOS MAL ??», «LA SECCION 1b ESTA QUE NO DAN DESEOS DE
ANALIZAR ASI DE VERDAD», «LA SECCION DE IV30-G8 … ESTA EN NA UNAVAILABLE TODOS TODOS». Acta: ACTA_LEGIBILIDAD_V293.md.
"""
import csv
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
from g8common import ingest as ING  # noqa: E402
from g8fakes import Clock  # noqa: E402
import probe_bde_es10y_evidence as P  # noqa: E402

HTML = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")


def node(prog):
    return json.loads(subprocess.check_output(["node", "-e", prog], text=True))


def board(j, est=None, expr="boardRows(J)"):
    a = HTML.index("                var ORDER8 = ["); b = HTML.index("                function render(j) {", a)
    pre = ("var estTails=%s, RED='r', MUTE='m';function esc(s){return String(s==null?'':s);}"
           "function nz(x){return x!=null&&isFinite(x);}" % json.dumps(est))
    return node(pre + HTML[a:b] + "var J=%s;process.stdout.write(JSON.stringify(%s));" % (json.dumps(j), expr))


def ccy(nom, rny, tp, fx, **kw):
    v = {"t0": "2026-11-24", "d_nom": nom, "d_rny": rny, "d_tp": tp, "d_fx": fx, "d_2y": 1.0, "d_be": 1.0, "theta": 20.0,
         "emitter": True, "signal": "OFF", "context_last": {"nominal": {"date": "2026-12-23"}}}
    v.update(kw)
    return v


def sample():
    fx = {"EUR": -2.475, "GBP": -2.496, "JPY": -1.796, "AUD": -1.898, "NZD": -1.558, "CAD": -0.254, "CHF": -3.194}
    c = {k: ccy(1.0, 0.5, 0.5, v) for k, v in fx.items()}
    c["USD"] = ccy(13.0, 11.9, -1.2, round(-sum(fx.values()) / 7, 3))
    c["CHF"].update(d_fx=None, d_2y=None, d_be=None, emitter=False)
    c["JPY"].update(d_nom=-6.0, d_rny=15.0, d_tp=-16.0)
    c["GBP"].update(d_nom=None, d_rny=None, d_tp=None, d_2y=None, d_be=None)
    return {"as_of": "2026-12-24", "currencies": c}


EST = {"currencies": {"GBP": {"window22": {"2026-12-24": {"date": "2026-12-24", "d_nom": -6.2, "d_rny": -10.1, "d_rny_err": 5.5, "d_tp": 4.4, "d_2y": -12.5, "d_be": 4.0}}}}}


class Board(unittest.TestCase):
    def test_relative_is_against_the_other_seven_and_adds_up(self):
        rows = {r["c"]: r for r in board(sample(), EST)}
        self.assertEqual(list(rows), ["USD", "EUR", "JPY", "GBP", "CAD", "AUD", "NZD", "CHF"])
        noms = {k: r["nom"] for k, r in rows.items()}
        self.assertAlmostEqual(rows["USD"]["yRel"], 13.0 - (sum(noms.values()) - 13.0) / 7, places=9)
        self.assertAlmostEqual(sum(r["yRel"] for r in rows.values()), 0.0, places=9)
        self.assertAlmostEqual(sum(r["fxRel"] for r in rows.values()), 0.0, places=9)
        self.assertAlmostEqual(rows["USD"]["fxRel"], 1.953, places=2)          # the same dollar as §07

    def test_franc_comes_from_the_dollar_basket(self):
        self.assertAlmostEqual({r["c"]: r for r in board(sample(), EST)}["CHF"]["fx"], -3.194, delta=0.01)
        j = json.loads((ROOT / "data" / "S01B.json").read_text())
        cur = j["currencies"]
        rates = {r[""]: r for r in csv.DictReader((ROOT / "data" / "usd_factor" / "ecb_rates.csv").open())}
        t0, t = cur["USD"].get("fx_asof_t0"), cur["USD"].get("fx_asof_t")
        if t0 in rates and t in rates and all(cur[c].get("d_fx") is not None for c in cur if c != "CHF"):
            real = 100 * (math.log(float(rates[t]["USD"]) / float(rates[t]["CHF"])) - math.log(float(rates[t0]["USD"]) / float(rates[t0]["CHF"])))
            self.assertAlmostEqual({r["c"]: r for r in board(j)}["CHF"]["fx"], real, delta=0.05)

    def test_estimates_are_marked_and_missing_is_never_zero(self):
        rows = {r["c"]: r for r in board(sample(), EST)}
        self.assertEqual((rows["GBP"]["nom"], rows["GBP"]["est"]["nom"]), (-6.2, True))
        self.assertFalse(rows["USD"]["est"]["nom"])
        rows = {r["c"]: r for r in board(sample())}                              # without the estimate
        self.assertEqual((rows["GBP"]["nom"], rows["GBP"]["yRel"], rows["GBP"]["side"]), (None, None, "na"))
        out = board(sample(), None, "board(J)")
        self.assertIn("not enough data", out)
        self.assertNotIn("NaN", out)
        self.assertNotIn("undefined", out)

    def test_reading_says_aligned_or_divergence(self):
        j = sample()
        rows = {r["c"]: r for r in board(j, EST)}
        self.assertEqual(rows["USD"]["side"], "same")
        self.assertEqual(rows["JPY"]["driver"], "rate path up, term premium down: they pull apart")
        j["currencies"]["EUR"]["d_nom"] = 20.0
        self.assertEqual({r["c"]: r for r in board(j, EST)}["EUR"]["side"], "div")

    def test_nothing_was_removed_the_old_table_is_folded(self):
        self.assertIn("getElementById('s01b-board').innerHTML = board(j)", HTML)   # ARGOS reads #s01b-panel: the board stays out
        self.assertIn("var h = '<details class=\"s1-more\">", HTML)
        for col in ("ΔFIT", "RESID", "Persist", "ACM as-of", "events this session", "a3Row(c)"):
            self.assertIn(col, HTML)


class Floor(unittest.TestCase):
    def test_last_real_fixing_is_drawn_after_the_row_argos_reads(self):
        a = HTML.index("function floorShowLastReal("); b = HTML.index("/* v2.5.8: one currency at a time", a)
        prog = ("var cells=[0,1,2,3,4,5].map(function(){return {innerHTML:'',sub:{textContent:''},querySelector:function(){return this.sub;}};});"
                "var el={querySelector:function(q){return q.indexOf('NZD')>0?{cells:cells}:null;}};function proxyBandTitle(){return '';}"
                "var PAIRS=[{ccy:'NZD',ref:'OCR'},{ccy:'EUR',ref:'DFR'}];" + HTML[a:b] +
                "var s=[{d:'20261216',v:5.0000001}];s._rfrLast={status:'PROXY',source:'NZD_OCR',proxyDate:'2026-12-22'};var e=[{d:'20261223',v:-5}];e._rfrLast={};"
                "floorShowLastReal(el,{NZD:s,EUR:e});process.stdout.write(JSON.stringify(cells.map(function(c){return c.innerHTML+c.sub.textContent;})));")
        c = node(prog)
        self.assertIn("last real 2026-12-16", c[0])
        self.assertIn(">+5.0<", c[1])
        self.assertIn("LAST REAL FIXING 12-16", c[5])
        self.assertEqual(c[4], "")


class DqmChip(unittest.TestCase):
    def split(self, health, dqm):
        m = re.search(r"var _health = null;\nfunction dqmSplit\(list\) \{.*?\n\}\n", HTML, re.S).group(0)
        return node("var window={G8DQM:{FEED_REGISTRY:{GBP_ACM:{urls:['https://x/data/ACM_G8_GBP.csv']},EUR_ACM:{urls:['https://x/data/ACM_G8_EUR.csv']}}}};" + m +
                    "_health=%s;process.stdout.write(JSON.stringify(dqmSplit(%s)));" % (json.dumps(health), json.dumps(dqm)))

    def test_only_a_proven_source_gap_turns_amber(self):
        gap = {"issues": [{"file": "ACM_G8_GBP.csv", "status": "SOURCE_GAP", "have_max": "2026-12-04", "gap_since": "2026-12-07"},
                          {"file": "ACM_G8_EUR.csv", "status": "LATE", "have_max": "2026-12-04"}]}
        dqm = [{"feed": "GBP_ACM", "status": "DEAD"}, {"feed": "EUR_ACM", "status": "STALE"}]
        r = self.split(gap, dqm)
        self.assertEqual([x["feed"] for x in r["bad"]], ["EUR_ACM"])
        self.assertEqual([x["text"] for x in r["gap"]], ["GBP term premium: official source paused since 2026-12-07 · estimate in use"])
        self.assertEqual(len(self.split(None, dqm)["bad"]), 2)                   # no health file: it stays red


class SpainEvidence(unittest.TestCase):
    CSV = '"CÓDIGO DE LA SERIE","D_G0B1F0ZP"\n"18 DIC 2026","3.71"\n"21 DIC 2026","3.72"\n'

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name
        os.makedirs(os.path.join(self.root, "data"))
        self.csv = os.path.join(self.root, "data", "ES_10Y_DAILY.csv")
        Path(self.csv).write_text("Date,Value,Source\n2026-12-21,3.72,x\n")
        clk = Clock()
        saved = (ING.TEST_TRANSPORT, ING.TEST_CLOCK if hasattr(ING, "TEST_CLOCK") else None)
        self.addCleanup(lambda: setattr(ING, "TEST_TRANSPORT", saved[0]))
        self.clk = clk

    def serve(self, status, body):
        ING.TEST_TRANSPORT = lambda m, u, h, b, ct, rt, tt: (status, {"content-type": "text/csv"}, body.encode("latin-1"))

    def test_consulted_without_news_is_recorded_and_the_csv_is_not_touched(self):
        before = Path(self.csv).read_bytes()
        self.serve(200, self.CSV)
        self.assertEqual(P.run(root=self.root), 0)
        ev = json.loads((Path(self.root) / "data/_ingest/evidence/ES_10Y_DAILY.csv.jsonl").read_text())
        self.assertEqual((ev["ok"], ev["src_max"], ev["repo_max_before"], ev["obs"], ev["wrote"]), (True, "2026-12-21", "2026-12-21", [], False))
        self.assertEqual(Path(self.csv).read_bytes(), before)

    def test_bad_answer_leaves_no_evidence(self):
        self.serve(200, "<html>maintenance</html>")
        self.assertEqual(P.run(root=self.root), 1)
        self.assertFalse((Path(self.root) / "data/_ingest/evidence/ES_10Y_DAILY.csv.jsonl").exists())

    def test_daily_runs_it(self):
        self.assertIn("python scripts/probe_bde_es10y_evidence.py", (ROOT / ".github/workflows/daily_update.yml").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
