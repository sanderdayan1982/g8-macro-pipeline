"""v2.9.4 · 25-dic-2026. Tercera auditoría de Astra y orden de Sander: «QUE REMEDIO MIJO , ARREGLA A VER SI DE VERDAD SE ARREGLA»,
«UN ERROR EN EL DASHBOARD SE ARRASTRA HASTA LA COMPARACION DE DIVISAS». Acta: ACTA_AUDITORIA_V294.md."""
import json
import re
import subprocess
import unittest
from pathlib import Path

from tests.test_legibilidad_v293 import EST, HTML, node, sample

ROOT = Path(__file__).resolve().parents[1]


def board(j, est, expr):
    a = HTML.index("                var ORDER8 = [")
    b = HTML.index("                function render(j) {", a)
    pre = ("var estTails=%s, RED='r', MUTE='m', AMBER='a';function esc(s){return String(s==null?'':s);}"
           "function nz(x){return x!=null&&isFinite(x);}" % json.dumps(est))
    return node(pre + HTML[a:b] + "var J=%s;process.stdout.write(JSON.stringify(%s));" % (json.dumps(j), expr))


def js(name_from, name_to, expr, pre=""):
    a = HTML.index(name_from)
    b = HTML.index(name_to, a)
    return json.loads(subprocess.check_output(["node", "-e", pre + HTML[a:b] + "process.stdout.write(JSON.stringify(%s));" % expr], text=True))


class Canada(unittest.TestCase):
    def test_the_maturities_really_differ(self):
        head, *rows = [x for x in (ROOT / "data/RY_G8_CAD.csv").read_text().splitlines()]
        self.assertIn("not 10Y", head)
        _, nom, real, be = rows[-1].split(",")
        self.assertGreater(abs(float(nom) - float(real) - float(be)), 0.1, "si algún día cuadra, hay que revisar la etiqueta")

    def test_every_long_bond_figure_says_so(self):
        self.assertGreaterEqual(HTML.count("longTag(c)"), 4)                 # §01: REAL, BE y sus dos diferenciales
        self.assertEqual(HTML.count("longBrief(r)"), 3)                      # §00: REAL, BE y REAL vs USD
        out = js("var LONG_CAD", "function cpiTag", "[longTag('CAD'),longTag('USD')]")
        self.assertIn("LONG BOND", out[0])
        self.assertEqual(out[1], "")
        self.assertIn("long bond</div>", board(sample(), EST, "board(J)"))


class Ctf(unittest.TestCase):
    def j(self):
        j = sample()
        for c in j["currencies"]:
            j["currencies"][c]["avail"] = "OK"
        j["currencies"]["GBP"]["avail"] = j["currencies"]["AUD"]["avail"] = "NO_DATA"
        return j

    def test_no_data_is_never_painted_as_off(self):
        # Orden de Sander, 25-dic-2026: «MUESTRA LA ESTIMACION Y QUE SE SEPA QUE ES ESTIMACION , NO DATA NO APLICA YA QUE SI HAY DATA
        # LO QUE ES ESTIMADO ASI QUE MENCIONANDOLO ES HONESTO Y SUFICIENTE CREO YO». «NO DATA» queda solo si tampoco hay estimación.
        out = board(self.j(), {}, "board(J)")
        self.assertIn("0 on of 5 evaluated · no data: GBP, AUD · CHF reading only", out)
        self.assertEqual(out.count(">NO DATA<"), 2)
        self.assertEqual(out.count(">OFF<"), 5)
        self.assertEqual(out.count("reading only</span>"), 1)

    def est(self, gbp=(4.4, 5.9), aud=(-4.8, 3.5)):
        w = lambda x: {"window22": {"2026-12-23": {"date": "2026-12-23", "d_tp": x[0], "d_tp_err": x[1]}}}
        return {"currencies": {"GBP": w(gbp), "AUD": w(aud)}}

    def ests(self, **kw):
        j = self.j()
        j["currencies"]["GBP"].update(theta=24.09, d_tp=None)
        j["currencies"]["AUD"].update(theta=18.09, d_tp=None)
        return board(j, self.est(**kw), "board(J)")

    def test_the_estimate_is_shown_and_named(self):
        out = self.ests()
        self.assertEqual((out.count("EST · BELOW"), out.count(">NO DATA<"), out.count(">OFF<")), (2, 0, 5))
        self.assertIn('premium +4 <span class="s1-est">EST</span> ±6 · needs +24', out)
        self.assertIn("0 on of 5 with official data · 2 EST: GBP below, AUD below · CHF reading only", out)

    def test_an_estimate_is_never_a_signal(self):
        out = self.ests(gbp=(40.0, 6.0), aud=(16.0, 3.5))
        self.assertIn("EST · ABOVE", out)
        self.assertIn("EST · TOO CLOSE TO CALL", out)
        self.assertIn("0 on of 5 with official data", out)
        self.assertNotIn(">ON<", out)

    def test_brief_says_the_same(self):
        t = "CTF: 0 on of 5 evaluated · ΔTP22 USD -1 · no data: GBP, AUD · CHF reading only"
        f = lambda l: js("function ctfWithEst(", "window.g8CtfBrief = ", "ctfWithEst(%s,%s)" % (json.dumps(t), json.dumps(l)))
        g, a = {"c": "GBP", "tp": 4.4, "theta": 24.09, "state": "below"}, {"c": "AUD", "tp": -4.8, "theta": 18.09, "state": "below"}
        self.assertEqual(f([g, a]), "CTF: 0 on of 5 with official data · ΔTP22 USD -1 · EST: GBP +4 EST below (needs +24), AUD -5 EST below (needs +18) · CHF reading only")
        self.assertEqual(f([g]), "CTF: 0 on of 5 with official data · ΔTP22 USD -1 · EST: GBP +4 EST below (needs +24) · no data: AUD · CHF reading only")
        self.assertEqual(f([]), t)

    def test_brief_counts_the_same(self):
        f = lambda t: js("function ctfText(t)", "function ratesTitle", "ctfText(%s)" % json.dumps(t))
        self.assertEqual(f("CTF ON: none · ΔTP22 USD -1 · not evaluated: GBP(NO_DATA), AUD(NO_DATA)"),
                         "CTF: 0 on of 5 evaluated · ΔTP22 USD -1 · no data: GBP, AUD · CHF reading only")
        self.assertEqual(f("CTF ON: USD, JPY · ΔTP22 USD +25"), "CTF: 2 on of 7 evaluated (USD, JPY) · ΔTP22 USD +25 · CHF reading only")
        self.assertEqual(f("f USD 21 s."), "f USD 21 s.")


class Headline(unittest.TestCase):
    def test_estimate_keeps_its_mark_and_shows_the_official_extreme(self):
        j = sample()
        j["currencies"]["JPY"]["d_nom"] = -3.0
        out = board(j, EST, "board(J)")
        tile = re.search(r"Yield down most vs G8</span><b>(.*?)</b><i>(.*?)</i>", out)
        self.assertIn("GBP", tile.group(1))
        self.assertIn("EST", tile.group(1))
        self.assertIn("official data only (7): JPY", tile.group(2))
        up = re.search(r"Yield up most vs G8</span><b>(.*?)</b>", out).group(1)
        self.assertNotIn("EST", up)

    def test_australian_real_and_breakeven_carry_the_estimate_mark(self):
        f = lambda d: js("function estLeg(d)", "function asOfLine(d)", "estLeg(%s)" % json.dumps(d))
        self.assertIn(">EST<", f({"est": {"rba": "2026-12-16"}, "nomAsOf": "2026-12-23"}))
        self.assertEqual((f({}), f({"est": {"rba": "x"}, "estNom": {"errBe": 1}})), ("", ""))
        self.assertEqual(HTML.count("estLeg(d) + longTag(c)"), 2)

    def test_same_rounding_as_the_technical_detail(self):
        bp = js("function bp(x)", "function pc(x)", "[-12.5,-3.5,-7.5,2.5,-0.4].map(bp)", "function nz(x){return x!=null&&isFinite(x);}")
        sg = js("function sgn(x, d)", "function bNum", "[-12.5,-3.5,-7.5,2.5,-0.4].map(function(x){return sgn(x,0).replace('−','-');})")
        self.assertEqual(bp, sg)

    def test_old_official_figures_show_their_date(self):
        f = lambda d: js("function oldDate(", "/* v2.9.4: how many", "oldDate(%s,'2026-12-24','Term premium')" % json.dumps(d), "function esc(s){return String(s);}")
        self.assertIn("12-04", f("2026-12-04"))
        self.assertIn("spread-late", f("2026-12-16"))
        self.assertEqual((f("2026-12-22"), f("2026-12-24"), f(None)), ("", "", ""))


class EveryEstimateSaysEst(unittest.TestCase):
    """Orden de Sander, 25-dic-2026: «TODOS LOS VALORES ESTIMADOS DENTRO DEL DASHBOARD SE DICEN , SE LES PONE : EST»."""

    def test_only_one_mark_on_the_page(self):
        self.assertNotIn("ᵉ", HTML)

    def test_swiss_model_rows_are_estimates(self):
        j = sample()
        j["currencies"]["CHF"].update(d_rny=3.6, d_tp=-0.3, quality_t="ACM_K3_NOWCAST_PARALLEL", quality_t0="ACM_K3_467m")
        out = board(j, EST, "board(J)")
        row = out[out.index('attr-ccy">CHF'):]
        self.assertEqual(row.count("<small>EST</small>"), 2)                       # senda y prima; el nominal es oficial
        self.assertIn('<small class="s1-est">EST</small></div>', row)              # y la frase que sale de ellas
        j["currencies"]["CHF"].update(quality_t="ACM_K3_468m")
        out = board(j, EST, "board(J)")
        self.assertNotIn("EST</small>", out[out.index('attr-ccy">CHF'):])

    def test_brief_marks_the_franc_model_change(self):
        t = "CTF: 0 on of 5 evaluated · ΔTP22 USD -1 CHF -0 · no data: GBP"
        self.assertEqual(js("function ctfWithEst(", "window.g8CtfBrief = ", "ctfWithEst(%s,[],['CHF'])" % json.dumps(t)),
                         "CTF: 0 on of 5 evaluated · ΔTP22 USD -1 CHF -0 EST · no data: GBP")
        self.assertEqual(HTML.count("n2(r.tp) + tpEst(r)"), 1)
        self.assertEqual(HTML.count("n2(r.tp_z) + tpEst(r)"), 1)

    def test_chart_draws_the_estimated_tail_apart(self):
        c = (ROOT / "docs/js/charts.js").read_text(encoding="utf-8")
        self.assertIn("dash: 'dot'", c)
        self.assertIn("EST since", c)
        self.assertIn("out[key].estTail = tail", (ROOT / "docs/js/data-loader.js").read_text(encoding="utf-8"))

    def test_argos_reads_the_number_beside_est(self):
        import sys
        sys.path.insert(0, str(ROOT / "scripts"))
        import argos_rates as A
        self.assertEqual(A._s01b_cell('<td><span>-7 EST</span></td>'), (-7, True))
        self.assertEqual(A._s01b_cell('<td><b>+4</b> <span>EST</span></td>'), (4, True))
        self.assertEqual(A._s01b_cell('<td><span>-7ᵉ</span></td>'), (-7, True))
        self.assertEqual(A._s01b_cell('<td>+12</td>'), (12, False))


class Rest(unittest.TestCase):
    def test_invalid_metal_regime_goes_first_and_is_not_green(self):
        self.assertIn("dataStale || regInvalid ? C.mute : b.col", HTML)
        self.assertIn("(regInvalid ? 'NOT VALID' : b.lbl)", HTML)
        self.assertIn("mkStat('MDP-Z', fmt(pubZ, 2), regInvalid ? C.mute : b.col)", HTML)

    def test_silver_reads_the_same_in_every_place(self):
        st = json.loads((ROOT / "data/MFV_G8_state.json").read_text())
        for m in ("XAU", "XAG"):
            s = st.get(m) or st["metals"][m]
            last = [x for x in (ROOT / ("data/MFV_G8_%s.csv" % m)).read_text().splitlines() if x[:4].isdigit()][-1].split(",")
            self.assertAlmostEqual(round(s["mdp_z"], 3), float(last[4]), places=3)

    def test_pos_check_left_the_page(self):
        # Orden expresa de Sander, 25-dic-2026: «Sí, quítalo» (COT del Brief y aviso «POS check against TradingView», ya están en POS-G8).
        # Antes este caso exigía el texto del aviso; ahora exige que no esté.
        self.assertNotIn("readings compared, reports of", (ROOT / "docs/index.html").read_text(encoding="utf-8"))
    def test_old_option_holes_are_folded(self):
        a = HTML.index("function renderInc(doc)")
        b = HTML.index("function bootInc", a)
        pre = "var el={innerHTML:''},document={getElementById:function(){return el;}};function escInc(s){return String(s);}function G8EN(s){return s;}"
        run = lambda d: json.loads(subprocess.check_output(["node", "-e", pre + HTML[a:b] + "renderInc({sessions:[{session:%s,label:'incomplete',products:['EUU']}]});process.stdout.write(JSON.stringify(el.innerHTML));" % d], text=True))
        old, new = run("'2026-12-03'"), run("new Date(Date.now()-86400000).toISOString().slice(0,10)")
        self.assertIn("⚠ Session", new)
        self.assertNotIn("<details", new)
        self.assertIn("Past incidents: 1", old)
        self.assertIn("Session 2026-12-03", old)
        self.assertNotIn("⚠", old)


if __name__ == "__main__":
    unittest.main()
