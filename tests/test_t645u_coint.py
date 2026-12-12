"""t645u (OWNER 12-dic-2026) · Tarea 1: test de cointegración pre-registrado en el gate QUALITY del MDP.

Casos sintéticos con semilla fija (fixture en código, sin datos vivos):
- un par cointegrado → coint_ok = true;
- dos paseos aleatorios independientes → coint_ok = false.
Además: regla de publicación de los viernes (cero look-ahead) y regla del gate.
"""
import os
import sys
import unittest

import numpy as np
import pandas as pd

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import metals_coint as MC  # noqa: E402

N = MC.COINT_WINDOW_WEEKS


def cointegrated_pair(seed=20261212):
    rng = np.random.default_rng(seed)
    x = np.cumsum(rng.normal(0.0, 1.0, N))
    u = np.zeros(N)
    e = rng.normal(0.0, 1.0, N)
    for t in range(1, N):
        u[t] = 0.5 * u[t - 1] + e[t]          # residuo estacionario AR(1)
    y = 1.0 + 0.8 * x + u
    return y, x


def independent_walks(seed=20261212):
    rng = np.random.default_rng(seed)
    y = np.cumsum(rng.normal(0.0, 1.0, N))
    x = np.cumsum(rng.normal(0.0, 1.0, N))
    return y, x


class PreRegisteredRule(unittest.TestCase):
    def test_rule_constants_are_the_pre_registered_ones(self):
        self.assertEqual(MC.COINT_WINDOW_WEEKS, 520)
        self.assertEqual(MC.COINT_ALPHA, 0.05)
        self.assertEqual(MC.COINT_RULE, "EG p<0.05 on static OLS levels, 520w, pre-registered 2026-12-12")
        self.assertEqual(MC.SIGNAL_DEF, "z*risk_w (no COT multiplier) since t645u 2026-12-12")

    def test_cointegrated_pair_passes(self):
        y, x = cointegrated_pair()
        stat, p = MC.eg_test(y, x.reshape(-1, 1))
        self.assertLess(p, 0.05)
        self.assertTrue(MC.coint_ok_from_p(p))
        self.assertGreaterEqual(MC.johansen_rank(np.column_stack([y, x])), 1)

    def test_independent_random_walks_fail(self):
        y, x = independent_walks()
        stat, p = MC.eg_test(y, x.reshape(-1, 1))
        self.assertGreaterEqual(p, 0.05)
        self.assertFalse(MC.coint_ok_from_p(p))

    def test_gate(self):
        self.assertEqual(MC.apply_gate("CLEAN", True), ("CLEAN", True, None))
        self.assertEqual(MC.apply_gate("CLEAN", False), ("REVIEW", False, "no cointegration"))
        self.assertEqual(MC.apply_gate("REVIEW", False), ("REVIEW", False, "no cointegration"))
        # PARTIAL_NO_COPPER: si falla la cointegración gana lo más restrictivo; si pasa, queda igual.
        self.assertEqual(MC.apply_gate("PARTIAL_NO_COPPER", False), ("REVIEW", False, "no cointegration"))
        self.assertEqual(MC.apply_gate("PARTIAL_NO_COPPER", True), ("PARTIAL_NO_COPPER", True, None))
        self.assertFalse(MC.coint_ok_from_p(None))
        self.assertFalse(MC.coint_ok_from_p(float("nan")))


class FridayPublication(unittest.TestCase):
    def daily(self):
        days = pd.bdate_range("2026-11-02", "2026-11-27")
        v = np.arange(len(days), dtype=float)
        # valor = índice del día de observación, para leer qué fecha se usó
        return pd.DataFrame({"LOGPX": v, "BE": v, "SL": v, "LOGNFA": v, "REAL": v, "DXY": v}, index=days), days

    def test_last_published_value_on_each_friday(self):
        daily, days = self.daily()
        fp = MC.friday_panel(daily, ["LOGPX", "BE", "DXY", "REAL_BRK"], rate_break="2026-11-20")
        pos = {d: i for i, d in enumerate(days)}
        fri = pd.Timestamp("2026-11-20")
        self.assertEqual(fp.loc[fri, "LOGPX"], pos[pd.Timestamp("2026-11-20")])   # precio T+0
        self.assertEqual(fp.loc[fri, "BE"], pos[pd.Timestamp("2026-11-19")])      # T+1: el jueves
        self.assertEqual(fp.loc[fri, "DXY"], pos[pd.Timestamp("2026-11-13")])     # H.10: viernes anterior
        self.assertEqual(fp.loc[fri, "REAL_BRK"], pos[pd.Timestamp("2026-11-19")])
        self.assertEqual(fp.loc[pd.Timestamp("2026-11-13"), "REAL_BRK"], 0.0)    # antes del quiebre

    def test_us_holiday_is_not_a_publication_day(self):
        # Viernes 2026-12-25 (Navidad): lo último publicado es del miércoles 23 (salió el jueves 24).
        cut = MC.publication_cutoff("2026-12-25", ("bd", 1))
        self.assertEqual(cut, pd.Timestamp("2026-12-23"))
        # Jueves 2026-11-26 (Acción de Gracias): el viernes 27 se conoce el dato del miércoles 25.
        self.assertEqual(MC.publication_cutoff("2026-11-27", ("bd", 1)), pd.Timestamp("2026-11-25"))


class MetalFields(unittest.TestCase):
    def test_fields_and_spec(self):
        rng = np.random.default_rng(7)
        days = pd.bdate_range("2014-01-01", "2026-12-11")
        x = np.cumsum(rng.normal(0, 0.01, len(days)))
        cols = {c: np.cumsum(rng.normal(0, 0.01, len(days))) for c in ("BE", "SL", "LOGNFA", "DXY", "REAL")}
        cols["LOGPX"] = 0.5 * cols["BE"] + 0.3 * cols["LOGNFA"] + rng.normal(0, 0.01, len(days))
        daily = pd.DataFrame(cols, index=days)
        out = MC.coint_metal("XAU", daily, ["const", "be", "slope", "log_nfa"], "2022-03-01")
        for k in ("coint_eg_stat", "coint_eg_p", "coint_johansen_rank", "coint_window_weeks",
                  "coint_window_start", "coint_window_end", "coint_ok", "coint_rule", "coint_spec", "coint_eg_p_base"):
            self.assertIn(k, out)
        self.assertNotIn("coint_error", out)
        self.assertEqual(out["coint_window_weeks"], 520)
        self.assertEqual(out["coint_spec"], ["be", "slope", "log_nfa", "dxy"])
        self.assertEqual(out["coint_window_end"], "2026-12-11")
        self.assertEqual(out["coint_eg_p_base"], out["coint_eg_p"])
        weeks = (pd.Timestamp(out["coint_window_end"]) - pd.Timestamp(out["coint_window_start"])).days / 7
        self.assertEqual(weeks, 519)

    def test_fails_closed_without_data(self):
        out = MC.coint_metal("XAG", None, ["const", "log_xau"])
        self.assertFalse(out["coint_ok"])
        self.assertIn("coint_error", out)
        self.assertEqual(MC.apply_gate("CLEAN", out["coint_ok"])[0], "REVIEW")


if __name__ == "__main__":
    unittest.main()
