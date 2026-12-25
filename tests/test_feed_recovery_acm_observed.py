"""Authorized institutional fixes (2026-12-22):
1. feed_recovery preserves brief.as_of.options like intradía.
2. ACM daily panel keeps only dates with official prints; complete-date math is unchanged.
"""
import hashlib
import os
import sys
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import acm_g8  # noqa: E402

# Orden de Sander, 25-dic-2026 («HAZ LOS ARREGLOS», tras «¿Pongo la prima del dólar al día con el Tesoro...?»): nuevo motor. Solo cambia
# de dónde salen los últimos días del 5Y y 10Y de EE. UU.; la fórmula es la misma. Acta: docs/actas/ACTA_V297.md.
ACM_G8_SHA256_PREV = "64ca6923040050676d4f4782b7d72003a2e43e78a894b20ac7e7265000f9615f"
ACM_G8_SHA256 = "3a536303c6908e6d0f77dc009890cff3055f6e8b609681a4d82a71cf9b152783"

WF_RECOVERY = os.path.join(ROOT, ".github", "workflows", "feed_recovery.yml")
WF_INTRADAY = os.path.join(ROOT, ".github", "workflows", "intraday_fetch.yml")


def _sha(rel):
    with open(os.path.join(ROOT, rel), "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _apply_daily(panel, params):
    grid_years = acm_g8.GRID_MONTHS / 12.0
    z_d, _lam = acm_g8.ns_fit_panel(panel, grid_years)
    z_d_dec = z_d / 100.0
    z_d_dec.columns = acm_g8.GRID_MONTHS
    factors = acm_g8.factors_from_yields(params, z_d_dec)
    y10 = acm_g8.affine_yields(params, factors, 120) * 100
    rny = acm_g8.affine_yields(params, factors, 120, risk_neutral=True) * 100
    tp = y10 - rny
    return pd.DataFrame({"Y10_FIT": y10, "RNY10": rny, "TP10": tp}, index=panel.index)


def _synthetic_history_and_params():
    months = pd.date_range("1990-01-31", periods=260, freq="ME")
    rng = np.random.default_rng(7)
    level = 4.0 + np.cumsum(rng.normal(0, 0.05, len(months)))
    slope = 1.0 + np.cumsum(rng.normal(0, 0.02, len(months)))
    curve = {}
    for n in acm_g8.GRID_MONTHS:
        tau = n / 12.0
        curve[n] = (level + slope * (1.0 - np.exp(-tau / 2.0))) / 100.0
    monthly = pd.DataFrame(curve, index=months)
    return acm_g8.acm_estimate(monthly)


def _complete_daily_panel():
    idx = pd.bdate_range("2026-09-14", periods=12)
    tenors = [0.5, 1.0, 2.0, 5.0, 10.0]
    data = {}
    for i, tenor in enumerate(tenors):
        data[tenor] = 4.2 + 0.08 * i + np.linspace(0.0, 0.11, len(idx))
    return pd.DataFrame(data, index=idx)


class FeedRecoveryPreservesOptions(unittest.TestCase):
    def test_recovery_matches_intraday_preserve_pattern(self):
        with open(WF_RECOVERY, encoding="utf-8") as fh:
            recovery = fh.read()
        with open(WF_INTRADAY, encoding="utf-8") as fh:
            intradaily = fh.read()
        for token in (
            'private_data.py pull "$RUNNER_TEMP/g8data" --rows 6,11,12',
            "python3 scripts/tools/private_data.py public-alerts",
            "python3 scripts/tools/preserve_brief_options_asof.py",
            "git reset -q -- data/alerts/private",
        ):
            self.assertIn(token, intradaily, token)
            self.assertIn(token, recovery, token)
        self.assertLess(recovery.index("Private data pull"), recovery.index("refresh_brief_snapshot.py"))
        self.assertLess(recovery.index("refresh_brief_snapshot.py"), recovery.index("public-alerts"))
        self.assertLess(recovery.index("public-alerts"), recovery.index("preserve_brief_options_asof.py"))
        self.assertLess(recovery.index("preserve_brief_options_asof.py"), recovery.index("git add data/"))


class AcmDailyObservedOnly(unittest.TestCase):
    def test_engine_hash_is_the_new_bytes(self):
        digest = _sha("scripts/acm_g8.py")
        self.assertEqual(digest, ACM_G8_SHA256)
        self.assertNotEqual(digest, ACM_G8_SHA256_PREV)

    def test_nan_tenor_does_not_carry_later_dates(self):
        idx = pd.bdate_range("2026-12-14", periods=6)  # 14,15,16,17,18,21
        bills = pd.Series(np.linspace(4.9, 5.0, len(idx)), index=idx)
        bonds = pd.Series([4.46, 4.47, 4.465], index=idx[:3])  # stops 16-dic
        with patch.dict(acm_g8.DAILY_FILES, {"XXX": {}}), \
             patch.dict(acm_g8.DAILY_FRED_EXTRA, {}, clear=False), \
             patch.dict(acm_g8.DAILY_DV_FILES, {}, clear=False), \
             patch.dict(acm_g8.DAILY_SOURCE_EXTRA, {"XXX": {0.25: lambda: bills, 2: lambda: bonds}}), \
             patch.object(acm_g8, "persist_extra", lambda *a, **k: None), \
             patch.object(pd.Timestamp, "today", classmethod(lambda cls: pd.Timestamp("2026-12-22"))):
            panel = acm_g8.build_daily_panel("XXX")
        self.assertEqual(list(panel.index.strftime("%Y-%m-%d")), ["2026-12-14", "2026-12-15", "2026-12-16"])
        self.assertFalse(panel.isna().any().any())
        self.assertFalse(panel.attrs["ffilled"].any())
        self.assertNotIn(pd.Timestamp("2026-12-17"), panel.index)
        self.assertNotIn(pd.Timestamp("2026-12-21"), panel.index)

    def test_complete_dates_acm_math_is_bit_identical(self):
        params = _synthetic_history_and_params()
        complete = _complete_daily_panel()
        baseline = _apply_daily(complete, params)

        gapped = complete.copy()
        extra = pd.bdate_range(complete.index[-1] + pd.Timedelta(days=1), periods=3)
        tail = pd.DataFrame({c: np.nan for c in complete.columns}, index=extra)
        tail[0.5] = 4.55
        tail[1.0] = 4.60
        raw = pd.concat([gapped, tail]).sort_index()
        observed = raw.dropna()
        self.assertTrue(observed.index.equals(complete.index))
        after = _apply_daily(observed, params)
        for col in ("Y10_FIT", "RNY10", "TP10"):
            np.testing.assert_array_equal(baseline[col].to_numpy(), after[col].to_numpy())
            self.assertEqual(baseline[col].to_numpy().tobytes(), after[col].to_numpy().tobytes())


if __name__ == "__main__":
    unittest.main()
