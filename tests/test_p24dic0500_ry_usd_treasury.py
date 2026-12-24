"""p24dic0500: RY_G8_USD toma la curva oficial del Tesoro cuando FRED va por detrás."""
import os
import sys
import unittest
from unittest import mock

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import real_yields_g8 as ry  # noqa: E402

NOM = pd.Series({pd.Timestamp("2026-12-21"): 5.02, pd.Timestamp("2026-12-22"): 5.02, pd.Timestamp("2026-12-23"): 5.03})
REAL = pd.Series({pd.Timestamp("2026-12-21"): 2.87, pd.Timestamp("2026-12-22"): 2.86, pd.Timestamp("2026-12-23"): 2.86})


def fake_curve(kind, column, year):
    return NOM if kind == "daily_treasury_yield_curve" else REAL


class RyUsdTreasury(unittest.TestCase):
    def fred(self, last):
        idx = pd.to_datetime(["2026-12-18", "2026-12-21", "2026-12-22"])
        idx = idx[idx <= pd.Timestamp(last)]
        return pd.Series([4.98, 5.02, 5.02][: len(idx)], index=idx), pd.Series([2.84, 2.87, 2.86][: len(idx)], index=idx)

    def test_adds_only_newer_treasury_day(self):
        nom, real = self.fred("2026-12-22")
        with mock.patch.object(ry, "_treasury_curve", side_effect=fake_curve):
            n2, r2 = ry.supplement_usd_with_treasury(nom, real, today="2026-12-24")
        self.assertEqual(n2.index[-1], pd.Timestamp("2026-12-23"))
        self.assertEqual(float(n2.iloc[-1]), 5.03)
        self.assertEqual(float(r2.iloc[-1]), 2.86)
        self.assertEqual(len(n2), 4)

    def test_noop_when_fred_current(self):
        idx = pd.to_datetime(["2026-12-22", "2026-12-23"])
        with mock.patch.object(ry, "_treasury_curve", side_effect=fake_curve):
            n2, r2 = ry.supplement_usd_with_treasury(pd.Series([5.02, 5.03], index=idx), pd.Series([2.86, 2.86], index=idx), today="2026-12-24")
        self.assertEqual(len(n2), 2)

    def test_requires_both_nominal_and_real(self):
        nom, real = self.fred("2026-12-22")
        def only_nom(kind, column, year):
            return NOM if kind == "daily_treasury_yield_curve" else REAL[REAL.index < pd.Timestamp("2026-12-23")]
        with mock.patch.object(ry, "_treasury_curve", side_effect=only_nom):
            n2, r2 = ry.supplement_usd_with_treasury(nom, real, today="2026-12-24")
        self.assertEqual(n2.index[-1], pd.Timestamp("2026-12-22"))

    def test_ignores_future_treasury_rows(self):
        nom, real = self.fred("2026-12-22")
        with mock.patch.object(ry, "_treasury_curve", side_effect=fake_curve):
            n2, r2 = ry.supplement_usd_with_treasury(nom, real, today="2026-12-22")
        self.assertEqual(n2.index[-1], pd.Timestamp("2026-12-22"))

    def test_treasury_failure_keeps_fred(self):
        def boom(*a, **k):
            raise OSError("down")
        fred = {"DGS10": self.fred("2026-12-22")[0], "DFII10": self.fred("2026-12-22")[1], "T10YIE": self.fred("2026-12-22")[0]}
        with mock.patch.object(ry, "fetch_fred", side_effect=lambda s: fred[s]), mock.patch.object(ry, "_treasury_curve", side_effect=boom):
            n, r, x, q, d = ry.build_usd()
        self.assertEqual(n.index[-1], pd.Timestamp("2026-12-22"))


if __name__ == "__main__":
    unittest.main()
