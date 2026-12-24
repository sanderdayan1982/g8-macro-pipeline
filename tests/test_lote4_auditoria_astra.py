"""Lote 4 (24-dic-2026, v2.9.0): fechas de los diferenciales, metales sin validez, POS, banda candidata y archivo EST. Sin red."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in ("scripts", "scripts/tools"):
    sys.path.insert(0, str(ROOT / p))

import est_track as K  # noqa: E402
import usd_factor_candidate as C  # noqa: E402

PAGE = (ROOT / "docs/index.html").read_text(encoding="utf-8")


def cut(a, b):
    i = PAGE.index(a)
    return PAGE[i:PAGE.index(b, i)]


def node(js):
    r = subprocess.run(["node", "-e", "const assert=require('assert');" + js], capture_output=True, text=True)
    if r.returncode:
        raise AssertionError(r.stderr[-1500:])


class Track(unittest.TestCase):
    D1, D2, B = date(2026, 12, 21), date(2026, 12, 22), date(2026, 12, 18)

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)

    def rows(self, v1, v2, off=None):
        est = {self.D1: {"TP10": (v1, 4.0), "H_BD": 1}, self.D2: {"TP10": (v2, 5.0), "H_BD": 4}}
        return {"GBP": K.candidates(est, {"TP10": off or {}}, {"TP10": (1.00, self.B)}, "M")}

    def test_append_only_and_small_changes_are_not_logged(self):
        K.append(self.root, "t1", self.rows(1.0500, 1.1000))
        first = (Path(self.root) / K.LOG).read_text()
        K.append(self.root, "t2", self.rows(1.0505, 1.1000))
        self.assertEqual((Path(self.root) / K.LOG).read_text(), first)
        log = K.append(self.root, "t3", self.rows(1.0600, 1.1000))
        self.assertEqual(len(log), 3)
        self.assertTrue((Path(self.root) / K.LOG).read_text().startswith(first))

    def test_official_dates_are_not_logged(self):
        self.assertEqual([r["DATE"] for r in self.rows(1.05, 1.10, {self.D1: 1.04})["GBP"]], ["20261222"])

    def test_score_uses_the_first_estimate_and_the_carry(self):
        K.append(self.root, "t1", self.rows(1.0500, 1.1000))
        log = K.append(self.root, "t2", self.rows(1.0400, 1.1000))
        s = K.score(log, {"GBP": {"TP10": {self.D1: 1.0400}}})["GBP"]["TP10"]
        self.assertEqual((s["n"], s["pending"]), (1, 1))
        self.assertEqual((s["mae_bp"], s["bias_bp"], s["carry_mae_bp"], s["inside_pct"]), (1.0, 1.0, 4.0, 100))
        s = K.score(log, {"GBP": {"TP10": {self.D1: 1.04, self.D2: 1.20}}})["GBP"]["TP10"]
        self.assertEqual((s["n"], s["mae_bp"], s["bias_bp"], s["inside_pct"]), (2, 5.5, -4.5, 50))
        self.assertEqual({k: v["n"] for k, v in s["by_h"].items()}, {"1-3": 1, "4-6": 1})

    def test_published_file_matches_the_contract(self):
        import g8step
        self.assertIsNone(g8step.validate(None, str(ROOT / K.LOG)))
        self.assertEqual((ROOT / K.LOG).read_text().split("\n", 1)[0].split(","), K.HEADER)


class Candidate(unittest.TestCase):
    def test_same_loop_as_the_engine(self):
        import random
        import numpy as np
        import pandas as pd
        import usd_factor as U
        self.assertEqual((C.BAND_LO, C.BAND_HI, C.HYST), (U.BAND_LO, U.BAND_HI, U.HYST))
        rnd = random.Random(3)
        for _ in range(60):
            p = [rnd.uniform(0, 100) for _ in range(rnd.randint(1, 40))]
            if rnd.random() < .3:
                p[0] = None
            s = pd.Series([np.nan if x is None else x for x in p])
            self.assertEqual(U.bands_with_hysteresis(s).iloc[-1], C.replay(p)[0])

    def test_counts(self):
        self.assertEqual(C.replay([10, 62.3, 57.5, 87.3]), ("COMUN", "DISPERSO", 1))
        self.assertEqual(C.replay([10, 80, 80]), ("COMUN", "DISPERSO", 2))
        self.assertEqual(C.replay([10, 80, 80, 80]), ("DISPERSO", None, 0))
        self.assertEqual(C.replay([10, 80, 10]), ("COMUN", None, 0))

    def test_only_written_when_it_agrees_with_the_published_band(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        can = Path(d) / "canonical.csv"
        can.write_text(",D_pct\n2026-12-22,10\n2026-12-24,87.3\n")
        ok = {"as_of": "2026-12-24", "dispersion": {"band": "COMUN"}}
        self.assertTrue(C.add_candidate(ok, str(can)))
        self.assertEqual(ok["dispersion"]["candidate"], {"band": "DISPERSO", "sessions": 1, "needed": 3})
        self.assertFalse(C.add_candidate(ok, str(can)))                       # idempotente
        for bad in ({"as_of": "2026-12-23", "dispersion": {"band": "COMUN"}}, {"as_of": "2026-12-24", "dispersion": {"band": "MIXTO"}}):
            C.add_candidate(bad, str(can))
            self.assertNotIn("candidate", bad["dispersion"])


@unittest.skipUnless(shutil.which("node"), "node required")
class Page(unittest.TestCase):
    def test_spread_dates_in_section_01(self):
        node(cut("function isoNorm(d) {", "\n}\n") + "\n}\n" + cut("function spreadStats(legA", "/* ── formatting") + """
const leg=(a)=>({series:a.map(x=>({d:x[0],v:x[1]})),lastDate:a[a.length-1][0]});
const usd=leg([[20261216,4.96],[20261217,4.99],[20261222,5.02],[20261223,5.03]]), gbp=leg([[20261216,4.97],[20261217,5.04]]);
const s=spreadStats(gbp,usd,252);
assert.equal(lastLegDate(gbp),'2026-12-17');assert(Math.abs(s.last-0.05)<1e-9);
const t=spreadDateTag(gbp,usd);
assert(t.includes('>12-17<')&&t.includes('spread-late'));
assert(!spreadDateTag(leg([[20261222,4.7]]),usd).includes('spread-late'));
assert.equal(weekdaysBetween('2026-12-18','2026-12-21'),1);
""")

    def test_brief_dates_chf_and_metals(self):
        node("function esc(t){return String(t);}" + cut("/* v2.9.0: date of the OFFICIAL nominal leg", "function ratesTitle(a) {") +
             cut("var _metals = null;", "function render(b) {") + """
const book=[{ccy:'USD',nom_asof:'2026-12-23'},{ccy:'GBP',nom_asof:'2026-12-17'},{ccy:'AUD',nom_asof:'2026-12-23',nom_rba_asof:'2026-12-16'},{ccy:'CHF',nom_asof:'2026-12-23'}];
const src={as_of:{rates_by_ccy:{USD:'2026-12-23'},rates_oldest:'2026-12-16',rates_oldest_ccy:['AUD']},book:book};
const a=ratesWithChf(src);
assert.equal(a.rates_by_ccy.CHF,'2026-12-23');assert.equal(a.rates_oldest,'2026-12-16');
assert.equal(src.as_of.rates_by_ccy.CHF,undefined);
assert(spreadDate(book[1],book[0]).includes('12-17')&&spreadDate(book[1],book[0]).includes('spread-late'));
assert(spreadDate(book[2],book[0]).includes('12-16'));assert.equal(spreadDate(book[0],book[0]),'');
const x={sec:'§04/§05 Metales MDP'}, t='XAU z +0.98 REVERSION [REVIEW] · XAG z −2.14 MOMENTUM (|z|≥2) [REVIEW] — valuation, not timing';
assert.equal(metalsText(x,t),t);
_metals={XAU:{regime_valid:false},XAG:{regime_valid:false}};
assert.equal(metalsText(x,t),'XAU REGIME NOT VALID (no cointegration) · z +0.98 for analysis only · XAG REGIME NOT VALID (no cointegration) · z −2.14 (|z|≥2) for analysis only — valuation, not timing');
_metals={XAU:{regime_valid:true},XAG:{}};
assert.equal(metalsText(x,t),t);assert.equal(metalsText({sec:'§02'},t),t);
assert.equal(factorText('z +0.84 · dispersion COMMON p87.3 · S 64 %'),'z +0.84 · dispersion COMMON confirmed, candidate DISPERSED (p87.3) · S 64 %');
assert.equal(factorText('dispersion MIXED p50.0 · S'),'dispersion MIXED p50.0 · S');
""")

    def test_band_candidate(self):
        node("function esc(t){return String(t);}function nz(x){return x!=null&&isFinite(x);}function G8EN(t){return t;}" +
             cut("function bandCandidate(d) {", "function header(uf) {") + """
assert(bandCandidate({band:'COMUN',D_pct:87.3,candidate:{band:'DISPERSO',sessions:1,needed:3}}).includes('CANDIDATE DISPERSO 1/3'));
assert(bandCandidate({band:'COMUN',D_pct:87.3}).includes('CANDIDATE DISPERSO<'));
assert.equal(bandCandidate({band:'COMUN',D_pct:12}),'');
""")

    def test_version_is_the_same_in_page_and_readme(self):
        import re
        v = re.search(r"Institutional Dashboard (v\d+\.\d+\.\d+)", PAGE).group(1)
        self.assertIn("**%s**" % v, (ROOT / "README.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
