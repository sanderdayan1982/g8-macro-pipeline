"""Lote 2 (24-dic-2026): cola diaria estimada GBP/AUD (scripts/est_tails.py) y sus consumidores. Sin red."""
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
for p in ("scripts", "scripts/tools"):
    sys.path.insert(0, str(ROOT / p))

import est_tails as T  # noqa: E402

GB = ["GBP_BILL_6M", "GBP_BILL_1Y", "GBP_BILL_2Y", "GBP_BILL_5Y", "GBP_BILL_10Y"]
EU = ["EUR_BILL_6M", "EUR_BILL_1Y", "EUR_BILL_2Y", "EUR_BILL_5Y", "EUR_BILL_10Y"]
MAP = {"Y10_FIT": (0.1, [0.0, 0.0, 0.1, 0.1, 0.8]), "RNY10": (0.5, [0.3, 0.2, 0.2, 0.1, 0.0])}


def days(n, end=date(2026, 12, 23)):
    out, d = [], end
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d -= timedelta(days=1)
    return out[::-1]


class Synthetic(unittest.TestCase):
    """Curvas simuladas: GBP = 0,5·EUR + 0,4·US + ruido; ACM = mapa lineal exacto."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        os.makedirs(os.path.join(self.root, "data", "usd_factor"))
        os.makedirs(os.path.join(self.root, "sources"))
        shutil.copy(ROOT / "sources" / "nowcast_tails.json", os.path.join(self.root, "sources"))
        rng = np.random.default_rng(7)
        self.D = D = days(700)
        n = len(D)
        walk = lambda s, x0: x0 + np.cumsum(rng.normal(0, s, n))
        eu, us = walk(0.03, 2.5), walk(0.03, 4.0)
        eur = {f: eu + 0.1 * i + np.cumsum(rng.normal(0, 0.004, n)) for i, f in enumerate(EU)}
        us2, us10, usbe = us, us + 0.3 + np.cumsum(rng.normal(0, 0.005, n)), walk(0.01, 2.2)
        self.gb = {f: 1.0 + 0.5 * eur[e] + 0.4 * us2 + np.cumsum(rng.normal(0, 0.006, n)) for f, e in zip(GB, EU)}
        self.be = 1.0 + usbe + np.cumsum(rng.normal(0, 0.003, n))
        for f, v in eur.items():
            self.bill(f, v)
        self.bill("US_BILL_2Y", us2)
        self.ry("USD", us10, usbe)
        self.b3, self.b6 = walk(0.01, 4.2), walk(0.01, 4.4)
        self.a2, self.a10 = walk(0.03, 4.0), walk(0.03, 4.5)
        self.bill("AUD_BILL_3M", self.b3)
        self.bill("AUD_BILL_6M", self.b6)
        self.cut_gb, self.cut_6m, self.cut_au = 4, 9, 5
        self.publish()
        with open(self.p("usd_factor/canonical.csv"), "w") as fh:
            fh.write("date,x\n" + "".join("%s,0\n" % d for d in D))

    def p(self, f):
        return os.path.join(self.root, "data", f)

    def bill(self, f, v, cut=0):
        k = len(self.D) - cut
        with open(self.p(f + ".csv"), "w") as fh:
            fh.write("DATE,OPEN,HIGH,LOW,CLOSE,VOLUME\n" + "".join("%s,%.6f,%.6f,%.6f,%.6f,0\n" % (d.strftime("%Y%m%d"), x, x, x, x) for d, x in list(zip(self.D, v))[:k]))

    def ry(self, c, nom, be, cut=0):
        k = len(self.D) - cut
        with open(self.p("RY_G8_%s.csv" % c), "w") as fh:
            fh.write("DATE,NOM10,REAL10,BE10\n" + "".join("%s,%.6f,%.6f,%.6f\n" % (d.strftime("%Y%m%d"), a, a - b, b) for d, a, b in list(zip(self.D, nom, be))[:k]))

    def acm(self, c, legs, coef, cut):
        k = len(self.D) - cut
        y = {n: a + sum(w * l for w, l in zip(ws, legs)) for n, (a, ws) in coef.items()}
        with open(self.p("ACM_G8_%s.csv" % c), "w") as fh:
            fh.write("DATE,Y10_FIT,RNY10,TP10,QUALITY\n" + "".join("%s,%.6f,%.6f,%.6f,ACM_K3\n" % (d.strftime("%Y%m%d"), f, r, f - r)
                                                                 for d, f, r in list(zip(self.D, y["Y10_FIT"], y["RNY10"]))[:k]))
        return y

    def publish(self):
        for f in GB:
            self.bill(f, self.gb[f], self.cut_6m if f == "GBP_BILL_6M" else self.cut_gb)
        self.ry("GBP", self.gb["GBP_BILL_10Y"], self.be, self.cut_gb)
        self.yg = self.acm("GBP", [self.gb[f] for f in GB], MAP, self.cut_6m)
        with open(self.p("AUD_NOM_2Y.csv"), "w") as fh:
            fh.write("Date,Value,Source\n" + "".join("%s,%.6f,RBA\n" % (d, x) for d, x in list(zip(self.D, self.a2))[:len(self.D) - self.cut_au]))
        self.ry("AUD", self.a10, self.a10 * 0 + 2.4, self.cut_au)
        self.ya = self.acm("AUD", [self.b3, self.b6, self.a2, self.a10], {"Y10_FIT": (0, [0, 0, 0.1, 0.9]), "RNY10": (1, [0.2, 0.3, 0.2, 0])}, self.cut_au)
        with open(self.p("AUD_NOWCAST.csv"), "w") as fh:
            fh.write("DATE,NOM2Y,NOM10,BE10,REAL10,H_BD,ERR2Y_BP,ERR10_BP,ERRBE_BP,BASE_DATE,MODEL\n")
            for h, i in enumerate(range(len(self.D) - self.cut_au, len(self.D)), 1):
                fh.write("%s,%.6f,%.6f,2.4,2.0,%d,4.0,4.0,2.0,20261216,EST_AUD_V2\n" % (self.D[i].strftime("%Y%m%d"), self.a2[i], self.a10[i], h))

    def rows(self, c):
        with open(self.p("est/EST_TAIL_%s.csv" % c)) as fh:
            return {r["DATE"]: r for r in csv.DictReader(fh)}

    def test_gap_and_tail_against_the_truth(self):
        meta, _ = T.run(self.root)
        g = meta["currencies"]["GBP"]
        self.assertEqual((g["status"], g["last_estimate"], g["base_curve"]), ("OK", "2026-12-23", self.D[-5].isoformat()))
        rows = self.rows("GBP")
        self.assertEqual(len(rows), self.cut_6m)
        tp = self.yg["Y10_FIT"] - self.yg["RNY10"]
        for i in range(len(self.D) - self.cut_6m, len(self.D)):
            r = rows[self.D[i].strftime("%Y%m%d")]
            self.assertLess(abs(float(r["TP10"]) - tp[i]) * 100, 4 * float(r["ERRTP_BP"]) + 0.5)
            self.assertAlmostEqual(float(r["Y10_FIT"]) - float(r["RNY10"]), float(r["TP10"]), places=3)
            gap = i < len(self.D) - self.cut_gb
            self.assertEqual(r["H_BD"] == "0", gap)
            self.assertEqual(r["NOM10Y"] == "", gap)                 # con curva oficial solo se estima el ACM
            if not gap:
                self.assertAlmostEqual(float(r["NOM10Y"]) - float(r["BE10"]), float(r["REAL10"]), places=3)
        err = [float(rows[d.strftime("%Y%m%d")]["ERR10_BP"]) for d in self.D[-4:]]
        self.assertEqual(err, sorted(err))                          # el error declarado crece con el horizonte

    def test_aud_uses_bills_and_nowcast_and_official_wins(self):
        T.run(self.root)
        r, tp = self.rows("AUD"), self.ya["Y10_FIT"] - self.ya["RNY10"]
        self.assertEqual(len(r), self.cut_au)
        self.assertAlmostEqual(float(r["20261223"]["TP10"]), tp[-1], places=2)
        self.assertEqual(r["20261223"]["NOM10Y"], "")                # el nominal AUD sigue en AUD_NOWCAST.csv (P-8)

    def test_official_replaces_estimate_and_history_is_kept(self):
        T.run(self.root)
        before = self.rows("GBP")
        self.cut_gb = self.cut_6m = 1
        self.publish()
        meta, est = T.run(self.root)
        self.assertEqual([d.isoformat() for d in est["GBP"]], ["2026-12-23"])
        after = self.rows("GBP")
        self.assertEqual(set(before), set(after))
        k = self.D[-3].strftime("%Y%m%d")
        self.assertEqual(before[k], after[k])
        self.assertNotIn("EST", Path(self.p("ACM_G8_GBP.csv")).read_text() + Path(self.p("RY_G8_GBP.csv")).read_text())

    def test_missing_input_is_reported_and_nothing_invented(self):
        os.remove(self.p("EUR_BILL_10Y.csv"))
        meta, est = T.run(self.root)
        self.assertEqual(meta["currencies"]["GBP"]["status"], "INPUT_MISSING")
        self.assertEqual(est["GBP"], {})
        self.assertEqual(meta["currencies"]["AUD"]["status"], "OK")

    def test_non_linear_acm_is_refused(self):
        s = Path(self.p("ACM_G8_GBP.csv")).read_text().split("\n")
        v = s[300].split(",")
        s[300] = ",".join([v[0], "%.4f" % (float(v[1]) + 0.5)] + v[2:])
        Path(self.p("ACM_G8_GBP.csv")).write_text("\n".join(s))
        meta, est = T.run(self.root)
        self.assertEqual(meta["currencies"]["GBP"]["status"], "MAP_NOT_EXACT")

    def test_window22_only_fills_what_is_not_official(self):
        w = T.run(self.root)[0]["currencies"]
        last = w["GBP"]["window22"]["2026-12-23"]
        i0 = len(self.D) - 1 - 22
        self.assertAlmostEqual(last["d_nom"], (float(self.rows("GBP")["20261223"]["NOM10Y"]) - self.gb["GBP_BILL_10Y"][i0]) * 100, delta=0.2)
        gap_day = self.D[-6].isoformat()                             # curva oficial, ACM no
        self.assertIn("d_tp", w["GBP"]["window22"][gap_day])
        self.assertNotIn("d_nom", w["GBP"]["window22"][gap_day])
        self.assertNotIn("d_nom", w["AUD"]["window22"]["2026-12-23"])


class Consumers(unittest.TestCase):
    def test_signal_engine_never_reads_the_estimate(self):
        for f in ("s01b.py", "acm_g8.py", "dashboard_alerts.py", "argos_rates.py"):
            self.assertNotIn("EST_TAIL", (ROOT / "scripts" / f).read_text(encoding="utf-8"), f)

    def test_workflow_order_guard_and_registry(self):
        s = (ROOT / ".github/workflows/daily_update.yml").read_text(encoding="utf-8")
        i = s.index("--name est_tails ")
        for before in ("acm_g8", "real_yields", "aud_nowcast"):
            self.assertLess(s.index("--name %s " % before), i)
        self.assertLess(i, s.index("--name bis_ocr "))
        self.assertLess(i, s.index("--name s01b_final "))
        import agent_gate as G
        for f in ("scripts/est_tails.py", "sources/nowcast_tails.json"):
            self.assertEqual(G.classify([f])["decision"], "OWNER")
        intraday = (ROOT / ".github/workflows/intraday_fetch.yml").read_text(encoding="utf-8")
        self.assertLess(intraday.index("id: feeds_retry"), intraday.index("run: python scripts/est_tails.py"))
        self.assertLess(intraday.index("run: python scripts/est_tails.py"), intraday.index("name: Publish valid data"))

    def test_nightly_guard_accepts_the_files(self):
        from g8common import series
        for c in ("GBP", "AUD"):
            s = series.parse((ROOT / "data/est" / ("EST_TAIL_%s.csv" % c)).read_bytes())
            self.assertEqual(s.value_col, "TP10")

    @unittest.skipUnless(shutil.which("node"), "node required")
    def test_page_extends_copies_and_keeps_official_for_spreads(self):
        h = (ROOT / "docs/index.html").read_text(encoding="utf-8")
        cut = lambda a, b: h[h.index(a):h.index(b, h.index(a))]
        js = (cut("function parseEstTail(t) {", "function asOfLine(d) {") + """
function isoNorm(d){d=String(d);return d.slice(0,4)+'-'+d.slice(4,6)+'-'+d.slice(6,8);}
function escAttr(s){return String(s);}
function statsCol(rows,k){return {last:rows[rows.length-1][k],lastDate:rows[rows.length-1].DATE};}
const assert=require('assert');
const csv='DATE,NOM2Y,NOM10Y,BE10,REAL10,Y10_FIT,RNY10,TP10,H_BD,ERR2Y_BP,ERR10_BP,ERRBE_BP,ERRREAL_BP,ERRRNY_BP,ERRTP_BP,BASE_DATE,BASE_ACM,MODEL\\n'+
 '20261217,,,,,5.01,3.21,1.80,0,,,,,2.0,2.4,20261217,20261204,EST_G8_V1\\n20261218,4.48,5.05,3.12,1.93,5.02,3.22,1.81,1,3.5,3.1,2.3,3.3,3.2,3.8,20261217,20261204,EST_G8_V1\\n';
const raw={GBP:{acm:[{DATE:20261204,TP10:1.76,RNY10:3.37,Y10_FIT:5.13}],ry:{rows:[{DATE:20261217,NOM10:5.03,REAL10:1.9,BE10:3.13}]}},estTail:{GBP:parseEstTail(csv)}};
const src=raw.GBP, t=applyEstTails(raw);
assert.equal(src.acm.length,1);assert.equal(src.ry.rows.length,1);
assert.equal(raw.GBP.acm.length,3);assert.equal(raw.GBP.ry.rows.length,2);
assert.equal(t.GBP.official.tp.last,1.76);assert.equal(t.GBP.official.nom.last,5.03);
assert(estTag(t.GBP.acm.tp,t.GBP.acm,'TP').includes('EST ±3.8 bp'));
assert.equal(t.GBP.nom.err,3.1);assert.equal(t.AUD,undefined);
assert.deepEqual(applyEstTails({GBP:src,estTail:{}}),{});
""")
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        self.assertRegex(h, r"estRow\(c, String\(j\.as_of\)\) \+ \(a3ok")


if __name__ == "__main__":
    unittest.main()
