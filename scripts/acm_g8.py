#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
acm_g8.py v2.6 — ACM Term Premium decomposition, multi-currency
(v2.6, 2026-09-21, E1 §01-b: persists the AUD/CAD 2Y daily series it already fetches for the daily
 panel to data/<CCY>_NOM_2Y.csv — consumer s01b.py context leg Δ2Y. Model, inputs and outputs unchanged.)
===============================================================
Adrian-Crump-Moench (2013) three-step OLS estimator.

ARCHITECTURE (two stages — validated by Monte Carlo, see VALIDATION below)
--------------------------------------------------------------------------
Stage 1  ESTIMATE on LONG monthly history (40y+ where available), fetched
         directly from primary sources at run time. A short sample cannot
         identify factor persistence: with 5y of data the recovered TP can
         be ANTI-correlated with the true one. Monte Carlo (this repo,
         test_acm_sim.py): 64 monthly obs -> median corr -0.65;
         500 monthly obs -> median corr +0.93, min 0.90.

Stage 2  APPLY estimated affine loadings to the pipeline's DAILY curve CSVs
         (OHLCV Pine-Seeds format) -> daily Y10_FIT / RNY10 / TP10 series.
         (Same practice as NY Fed: monthly estimation, daily application.)

Coverage v2.2: USD (FRED 1985+, VALIDATED vs NY Fed: corr 0.948 levels /
0.889 monthly changes), EUR (ECB SDW 2004+, WARN borderline), JPY (MoF
1974+), GBP (BoE IADB 1975+, thin mid-curve: 4 tenors), CAD (BoC Valet
2001+, WARN borderline), AUD (RBA F1/F2 1969+). CHF/NZD = phase 1c proxy
via beta to USD TP (insufficient open long-history curve tenors).

Decomposition:  y10_fitted = RNY10 (expected path) + TP10 (term premium)

Outputs (data/):  ACM_G8_<CCY>.csv   columns: DATE,Y10_FIT,RNY10,TP10  (%)

Usage
-----
  python3 scripts/acm_g8.py USD            # estimate + daily apply + write CSV
  python3 scripts/acm_g8.py USD EUR
  python3 scripts/acm_g8.py --validate-us  # USD run + correlation vs NY Fed
                                           # ACM_TP_10Y.csv (PASS/REVIEW gate)
Run --validate-us BEFORE trusting any other currency: it is the empirical
gate for the whole implementation.

CAVEATS (structural, documented)
--------------------------------
* TP LEVEL depends on sample; use levels as relative inputs (Z-scores, deltas)
  — consistent with how the rest of the G8 system consumes data.
* EUR sample starts 2004 (ECB AAA curve): ~260 monthly obs. Expect higher
  estimation noise than USD. Bundesbank splice (1991+) is the phase 1b fix.
* requirements.txt: numpy, pandas (already present). No scipy.
"""

import io
import os
import sys
import time
import urllib.request

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from g8common import legacy as _g8legacy  # noqa: E402  (F7: HTTP común)
import pandas as pd

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
if not os.path.isdir(DATA_DIR):
    DATA_DIR = "data"

GRID_MONTHS = np.arange(1, 121)                        # monthly grid 1..120
RX_MATS = np.array([6, 12, 24, 36, 48, 60, 84, 120])   # excess-return maturities
K = 3                                                  # PCA factors (= NS dimensionality; K=5 requires Svensson curve — phase 1b)
MIN_OBS_MONTHLY = 240                                  # hard floor (20y) for estimation
WARN_OBS_MONTHLY = 420                                 # below this -> WARN (35y)
# History panel (Stage 1 estimation) still aligns tenors with a bounded carry.
# Daily application uses only dates where every tenor has an official print: no ffill.
FFILL_LIMIT = 8
# v2.4 (2026-09-13): documented per-currency exception. NZD open data (RBNZ B2 daily close)
# only carries bonds/bills from 2009-01 — no earlier open curve exists (the 1985-2017 file
# has only OCR/cash before 2009). Monte Carlo with the estimated NZ dynamics as truth
# (5 observed tenors + 8 bp noise, NS refit, 40 reps): T=136 months -> TP shape corr
# median 0.99, p10 0.96-0.98, worst 0.78. Shape (z-scores/deltas — how G8 consumes TP) is
# recoverable; LEVEL stays low-confidence and is flagged SHORT_SAMPLE downstream. Decision
# 2026-09-13: real fit beats the AUD-anchored proxy. Grows by one month every month.
MIN_OBS_OVERRIDE = {"NZD": 120}

UA = {"User-Agent": "Mozilla/5.0 (g8-macro-pipeline acm_g8/2.0)"}


# ============================================================== generic fetchers
def _http_get(url, timeout=90, retries=3):
    """F7 (2026-09-24): g8http debajo — sin reintentos de 4xx, Retry-After respetado, TLS verificado,
    presupuesto del script. `retries` se conserva por compatibilidad de firma (la política es la de g8http)."""
    return _g8legacy.http_get_text(url, timeout=timeout, headers=UA,
                                   budget_obj=_g8legacy.budget('acm_g8', 1200))


def fetch_fred(series_id, start="1962-01-01"):
    """FRED fetch. Primary: official API (needs FRED_API_KEY env var — fast,
    reliable for long histories). Fallback: fredgraph.csv (no key, but times
    out on multi-decade requests from GitHub Actions runners)."""
    api_key = os.environ.get("FRED_API_KEY", "").strip()
    raw = None
    if api_key:
        url = ("https://api.stlouisfed.org/fred/series/observations"
               f"?series_id={series_id}&api_key={api_key}"
               f"&file_type=json&observation_start={start}")
        try:
            raw = _http_get(url)
        except _g8legacy.LegacyHTTPError as e:            # F7: clave rechazada → endpoint sin clave, visible
            if e.cls != "FAIL_AUTH":
                raise
            print("::error title=FRED_API_KEY::FRED rechaza la clave (FAIL_AUTH) en %s; se usa fredgraph sin clave" % series_id)
            raw = None
    s = None
    if api_key and raw is not None:
        import json
        obs = json.loads(raw)["observations"]
        df = pd.DataFrame(obs)[["date", "value"]]
        df["date"] = pd.to_datetime(df["date"])
        s = pd.to_numeric(df.set_index("date")["value"], errors="coerce").dropna()
    if s is None:
        url = (f"https://fred.stlouisfed.org/graph/fredgraph.csv"
               f"?id={series_id}&cosd={start}")
        raw = _http_get(url)
        df = pd.read_csv(io.StringIO(raw))
        df.columns = ["DATE", "VAL"]
        df["DATE"] = pd.to_datetime(df["DATE"])
        s = pd.to_numeric(df.set_index("DATE")["VAL"], errors="coerce").dropna()
    print(f"    [FRED {series_id}] {len(s)} obs  "
          f"{s.index[0].date()} → {s.index[-1].date()}")
    return s.sort_index()


def fetch_ecb_yc(tenor_code, start="2004-09-06"):
    """ECB SDW euro-area AAA zero-coupon spot yield (same source as fetch_eur_bills)."""
    key = f"B.U2.EUR.4F.G_N_A.SV_C_YM.SR_{tenor_code}"
    url = (f"https://data-api.ecb.europa.eu/service/data/YC/{key}"
           f"?startPeriod={start}&format=csvdata")
    raw = _http_get(url)
    df = pd.read_csv(io.StringIO(raw))
    df = df[["TIME_PERIOD", "OBS_VALUE"]]
    df["TIME_PERIOD"] = pd.to_datetime(df["TIME_PERIOD"])
    s = pd.to_numeric(df.set_index("TIME_PERIOD")["OBS_VALUE"], errors="coerce").dropna()
    print(f"    [ECB SR_{tenor_code}] {len(s)} obs  {s.index[0].date()} → {s.index[-1].date()}")
    return s.sort_index()




def fetch_mof_jgb(tenor_label):
    """Japan MoF JGB constant-maturity yields, 1974+ (historical) + current year.
    tenor_label: '1Y','2Y',...,'10Y'. Missing values are '-'."""
    urls = [
        "https://www.mof.go.jp/english/policy/jgbs/reference/interest_rate/historical/jgbcme_all.csv",
        "https://www.mof.go.jp/english/policy/jgbs/reference/interest_rate/jgbcme.csv",
    ]
    frames = []
    for url in urls:
        raw = _http_get(url)
        lines = raw.splitlines()
        # locate header row starting with 'Date'
        h = next(i for i, ln in enumerate(lines) if ln.startswith("Date"))
        df = pd.read_csv(io.StringIO("\n".join(lines[h:])))
        df["Date"] = pd.to_datetime(df["Date"], errors="coerce")
        df = df.dropna(subset=["Date"]).set_index("Date")
        frames.append(pd.to_numeric(df[tenor_label].replace("-", np.nan),
                                    errors="coerce"))
    s = pd.concat(frames)
    s = s[~s.index.duplicated(keep="last")].dropna().sort_index()
    print(f"    [MoF JGB {tenor_label}] {len(s)} obs  "
          f"{s.index[0].date()} → {s.index[-1].date()}")
    return s


_VALET_CACHE = {}

def fetch_valet_group(group, series_id):
    """Bank of Canada Valet group CSV -> one series. Caches the group download."""
    if group not in _VALET_CACHE:
        url = (f"https://www.bankofcanada.ca/valet/observations/group/{group}/csv"
               f"?start_date=1990-01-01")
        raw = _http_get(url)
        pos = raw.find('"OBSERVATIONS"')
        df = pd.read_csv(io.StringIO(raw[pos:].split("\n", 1)[1]))
        df.columns = [c.strip().strip('"') for c in df.columns]
        df["date"] = pd.to_datetime(df["date"])
        _VALET_CACHE[group] = df.set_index("date")
    df = _VALET_CACHE[group]
    s = pd.to_numeric(df[series_id], errors="coerce").dropna().sort_index()
    print(f"    [Valet {series_id}] {len(s)} obs  "
          f"{s.index[0].date()} → {s.index[-1].date()}")
    return s


def fetch_valet_series(candidates):
    """Try a cascade of Valet single-series endpoints, return first that works."""
    for sid in candidates:
        try:
            url = (f"https://www.bankofcanada.ca/valet/observations/{sid}/csv"
                   f"?start_date=1980-01-01")
            raw = _http_get(url, retries=1)
            pos = raw.find('"OBSERVATIONS"')
            df = pd.read_csv(io.StringIO(raw[pos:].split("\n", 1)[1]))
            df.columns = [c.strip().strip('"') for c in df.columns]
            df["date"] = pd.to_datetime(df["date"])
            s = pd.to_numeric(df.set_index("date")[sid], errors="coerce").dropna()
            if len(s) > 100:
                print(f"    [Valet {sid}] {len(s)} obs  "
                      f"{s.index[0].date()} → {s.index[-1].date()}")
                return s.sort_index()
        except Exception as e:                                     # noqa: BLE001
            print(f"    [Valet {sid}] failed ({e}) — trying next candidate")
    raise RuntimeError(f"all Valet candidates failed: {candidates}")


def fetch_boe_iadb(series_codes, datefrom="01/Jan/1975"):
    """Bank of England IADB CSV (multi-series). Returns DataFrame col=code."""
    today = pd.Timestamp.today().strftime("%d/%b/%Y")
    url = ("https://www.bankofengland.co.uk/boeapps/database/"
           "_iadb-fromshowcolumns.asp?csv.x=yes"
           f"&Datefrom={datefrom}&Dateto={today}"
           f"&SeriesCodes={','.join(series_codes)}"
           "&CSVF=TN&UsingCodes=Y&VPD=Y&VFD=N")
    raw = _http_get(url)
    df = pd.read_csv(io.StringIO(raw))
    df.columns = [c.strip() for c in df.columns]
    df[df.columns[0]] = pd.to_datetime(df[df.columns[0]], format="%d %b %Y",
                                       errors="coerce")
    df = df.dropna(subset=[df.columns[0]]).set_index(df.columns[0])
    for c in df.columns:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    print(f"    [BoE IADB] {list(df.columns)}  {len(df)} rows  "
          f"{df.index[0].date()} → {df.index[-1].date()}")
    return df.sort_index()


_BOE_CACHE = {}

def fetch_boe(code):
    key = "GBP_ZC"
    if key not in _BOE_CACHE:
        _BOE_CACHE[key] = fetch_boe_iadb(
            ["IUDBEDR", "IUDSNZC", "IUDMNZC", "IUDLNZC"])
    return _BOE_CACHE[key][code].dropna()


_RBA_CACHE = {}

def fetch_rba_xls(urls, series_id):
    """RBA statistical table (.xlsx/.xls) -> one series by Series ID row.
    urls: cascade of candidate URLs (RBA migrated monthly hist tables from
    /xls-hist/*.xls to /xls/*.xlsx; try both)."""
    key = tuple(urls)
    if key not in _RBA_CACHE:
        content, last = None, None
        for url in urls:
            try:
                content = _g8legacy.http_get_bytes(url, timeout=90, headers=UA,
                                                   budget_obj=_g8legacy.budget('acm_g8', 1200))   # F7
                print(f"    [RBA] using {url}")
                break
            except Exception as e:                                 # noqa: BLE001
                last = e
                print(f"    [RBA] {url} failed ({e}) — trying next candidate")
        if content is None:
            raise RuntimeError(f"all RBA candidates failed: {urls} :: {last}")
        # locate the ID row: modern files use "Series ID", legacy use "Mnemonic",
        # in any column of any sheet
        sheets = pd.read_excel(io.BytesIO(content), header=None, sheet_name=None)
        df = None
        for sname, raw in sheets.items():
            cells = raw.iloc[:40].astype(str).apply(
                lambda col: col.str.strip().str.lower())
            hit = None
            for r in range(min(40, len(raw))):
                for c in range(raw.shape[1]):
                    if cells.iloc[r, c] in ("series id", "mnemonic"):
                        hit = (r, c)
                        break
                if hit:
                    break
            if hit is None:
                continue
            r, c = hit
            sub = raw.iloc[r + 1:, c:].copy()
            sub.columns = raw.iloc[r, c:].astype(str).str.strip()
            sub = sub.rename(columns={sub.columns[0]: "DATE"})
            sub["DATE"] = pd.to_datetime(sub["DATE"], errors="coerce")
            sub = sub.dropna(subset=["DATE"]).set_index("DATE")
            if len(sub) > 0:
                df = sub
                print(f"    [RBA] sheet '{sname}': ID row {r} "
                      f"({cells.iloc[r, c]}), {len(sub)} rows")
                break
        if df is None:
            raise RuntimeError("no 'Series ID'/'Mnemonic' row found in any sheet")
        _RBA_CACHE[key] = df
    df = _RBA_CACHE[key]
    if series_id not in df.columns:
        cand = [c for c in df.columns if "FCMY" in str(c) or "FIRMM" in str(c)]
        raise RuntimeError(f"series {series_id} not in table; available: {cand}")
    s = pd.to_numeric(df[series_id], errors="coerce").dropna()
    print(f"    [RBA {series_id}] {len(s)} obs  "
          f"{s.index[0].date()} → {s.index[-1].date()}")
    return s.sort_index()


def fetch_rba_concat(tables, series_id):
    """Concatenate one series across multiple RBA tables (RBA splits F2 history:
    f02histhist.xls covers 1969-2013, f02hist.xlsx covers 2013+)."""
    parts = []
    for urls in tables:
        try:
            parts.append(fetch_rba_xls(urls, series_id))
        except Exception as e:                                     # noqa: BLE001
            print(f"    [RBA concat] {series_id} missing in one table ({e})")
    if not parts:
        raise RuntimeError(f"{series_id}: no RBA table provided data")
    s = pd.concat(parts)
    s = s[~s.index.duplicated(keep="last")].sort_index()
    print(f"    [RBA {series_id} TOTAL] {len(s)} obs  "
          f"{s.index[0].date()} → {s.index[-1].date()}")
    return s


# =================================================== per-currency configuration
# RBA table URL candidates (RBA migrated hist tables to .xlsx under /xls/)
RBA_F1_HIST = ["https://www.rba.gov.au/statistics/tables/xls/f01hist.xlsx",
               "https://www.rba.gov.au/statistics/tables/xls-hist/f01hist.xls"]
RBA_F2_HIST = ["https://www.rba.gov.au/statistics/tables/xls/f02hist.xlsx",
               "https://www.rba.gov.au/statistics/tables/xls-hist/f02hist.xls"]
RBA_F2_DAILY = ["https://www.rba.gov.au/statistics/tables/xls/f02d.xlsx",
                "https://www.rba.gov.au/statistics/tables/xls/f02d.xls"]
RBA_F2_HIST_OLD = ["https://www.rba.gov.au/statistics/tables/xls-hist/f02histhist.xls"]
RBA_F2_ALL = [RBA_F2_HIST_OLD, RBA_F2_HIST]   # 1969-2013 + 2013-present

# Long-history sources for ESTIMATION (tenor years -> callable)
HIST_SOURCES = {
    "USD": {  # FRED constant-maturity Treasuries; common sample from 1985+
        0.25: lambda: fetch_fred("DGS3MO", "1982-01-04"),
        1:    lambda: fetch_fred("DGS1"),
        2:    lambda: fetch_fred("DGS2", "1976-06-01"),
        3:    lambda: fetch_fred("DGS3"),
        5:    lambda: fetch_fred("DGS5"),
        7:    lambda: fetch_fred("DGS7", "1969-07-01"),
        10:   lambda: fetch_fred("DGS10"),
    },
    "EUR": {  # ECB AAA curve, 2004-09+ (WARN: borderline sample length)
        0.25: lambda: fetch_ecb_yc("3M"),
        0.5:  lambda: fetch_ecb_yc("6M"),
        1:    lambda: fetch_ecb_yc("1Y"),
        2:    lambda: fetch_ecb_yc("2Y"),
        3:    lambda: fetch_ecb_yc("3Y"),
        5:    lambda: fetch_ecb_yc("5Y"),
        7:    lambda: fetch_ecb_yc("7Y"),
        10:   lambda: fetch_ecb_yc("10Y"),
    },
    "JPY": {  # MoF constant-maturity JGB curve, 1974+ — best sample after USD
        1: lambda: fetch_mof_jgb("1Y"),  2: lambda: fetch_mof_jgb("2Y"),
        3: lambda: fetch_mof_jgb("3Y"),  4: lambda: fetch_mof_jgb("4Y"),
        5: lambda: fetch_mof_jgb("5Y"),  6: lambda: fetch_mof_jgb("6Y"),
        7: lambda: fetch_mof_jgb("7Y"),  8: lambda: fetch_mof_jgb("8Y"),
        9: lambda: fetch_mof_jgb("9Y"),  10: lambda: fetch_mof_jgb("10Y"),
    },
    "GBP": {  # BoE IADB zero-coupon gilts + Bank Rate; thin mid-curve (4 tenors)
        0.08: lambda: fetch_boe("IUDBEDR"),    # Bank Rate as short anchor
        5:    lambda: fetch_boe("IUDSNZC"),
        10:   lambda: fetch_boe("IUDMNZC"),
        20:   lambda: fetch_boe("IUDLNZC"),
    },
    "CAD": {  # Valet benchmarks 2001+ (WARN: borderline) + 3M tbill cascade
        0.25: lambda: fetch_valet_series(["V122531", "V80691344", "V39065"]),
        2:    lambda: fetch_valet_group("bond_yields_benchmark", "BD.CDN.2YR.DQ.YLD"),
        3:    lambda: fetch_valet_group("bond_yields_benchmark", "BD.CDN.3YR.DQ.YLD"),
        5:    lambda: fetch_valet_group("bond_yields_benchmark", "BD.CDN.5YR.DQ.YLD"),
        7:    lambda: fetch_valet_group("bond_yields_benchmark", "BD.CDN.7YR.DQ.YLD"),
        10:   lambda: fetch_valet_group("bond_yields_benchmark", "BD.CDN.10YR.DQ.YLD"),
    },
    "AUD": {  # RBA F2 monthly 1969+ (AGS yields) + F1 90d bank bills
        0.25: lambda: fetch_rba_xls(RBA_F1_HIST, "FIRMMBAB90"),
        2:    lambda: fetch_rba_concat(RBA_F2_ALL, "FCMYGBAG2"),
        3:    lambda: fetch_rba_concat(RBA_F2_ALL, "FCMYGBAG3"),
        5:    lambda: fetch_rba_concat(RBA_F2_ALL, "FCMYGBAG5"),
        10:   lambda: fetch_rba_concat(RBA_F2_ALL, "FCMYGBAG10"),
    },
    # v2.3 (2026-09-13): NZD — RBNZ B2 daily close spliced 1985-2017 + 2018-current by the
    # operator's local fetch (fetch_nzd_b2.py v1.4, RBNZ WAF blocks datacenter IPs), read
    # from the repo CSVs (Date,Value). 5 tenors (90d bill, 1/2/5/10Y bonds) — same spirit as
    # AUD (5 tenors). Refuses (< MIN_OBS_MONTHLY) until the history splice has landed; the
    # workflow then keeps the AUD-anchored proxy (nzd_tp_synth.py) as fallback.
    "NZD": {
        0.25: lambda: load_dv("NZD_BILL_90D.csv"),
        1:    lambda: load_dv("NZD_BOND_1Y.csv"),
        2:    lambda: load_dv("NZD_BOND_2Y.csv"),
        5:    lambda: load_dv("NZD_BOND_5Y.csv"),
        10:   lambda: load_dv("NZD_BOND_10Y.csv"),
    },
    # v2.5 (2026-09-13): CHF — SNB cube rendeiduebd (Confederation zero-coupon spot curve,
    # Nelson-Siegel-Svensson, DAILY since 1988-01-04, one methodology; the old rendoblid
    # cube froze 2025-07-31). Fetched on the operator's Mac (fetch_chf_snb.py; data.snb.ch
    # rejects datacenter IPs) → data/CHF_SPOT_<n>Y.csv. Published monthly: the daily
    # rows of a month land on the 1st of the next → NOWCAST rows (below) bridge the gap.
    "CHF": {
        1: lambda: load_dv("CHF_SPOT_1Y.csv"),   2: lambda: load_dv("CHF_SPOT_2Y.csv"),
        3: lambda: load_dv("CHF_SPOT_3Y.csv"),   4: lambda: load_dv("CHF_SPOT_4Y.csv"),
        5: lambda: load_dv("CHF_SPOT_5Y.csv"),   6: lambda: load_dv("CHF_SPOT_6Y.csv"),
        7: lambda: load_dv("CHF_SPOT_7Y.csv"),   8: lambda: load_dv("CHF_SPOT_8Y.csv"),
        9: lambda: load_dv("CHF_SPOT_9Y.csv"),   10: lambda: load_dv("CHF_SPOT_10Y.csv"),
    },
}

# Daily repo CSVs for APPLICATION (tenor years -> filename)
DAILY_FILES = {
    "USD": {0.25: "US_BILL_3M.csv", 0.5: "US_BILL_6M.csv",
            1: "US_BILL_1Y.csv", 2: "US_BILL_2Y.csv"},
    "EUR": {0.25: "EUR_BILL_3M.csv", 0.5: "EUR_BILL_6M.csv", 1: "EUR_BILL_1Y.csv",
            2: "EUR_BILL_2Y.csv", 5: "EUR_BILL_5Y.csv", 10: "EUR_BILL_10Y.csv"},
    "GBP": {0.5: "GBP_BILL_6M.csv", 1: "GBP_BILL_1Y.csv", 2: "GBP_BILL_2Y.csv",
            5: "GBP_BILL_5Y.csv", 10: "GBP_BILL_10Y.csv"},
    "JPY": {1: "JPY_BILL_1Y.csv", 2: "JPY_BILL_2Y.csv", 3: "JPY_BILL_3Y.csv",
            5: "JPY_BILL_5Y.csv", 10: "JPY_BILL_10Y.csv"},
    "CAD": {0.25: "CAD_BILL_3M.csv", 0.5: "CAD_BILL_6M.csv", 1: "CAD_BILL_1Y.csv"},
    "AUD": {0.25: "AUD_BILL_3M.csv", 0.5: "AUD_BILL_6M.csv"},
    "NZD": {},   # v2.3: daily panel = same B2 CSVs (DAILY_DV_FILES), last 5y slice
    "CHF": {},   # v2.5: idem, SNB curve CSVs
}
DAILY_DV_FILES = {
    "NZD": {0.25: "NZD_BILL_90D.csv", 1: "NZD_BOND_1Y.csv", 2: "NZD_BOND_2Y.csv",
            5: "NZD_BOND_5Y.csv", 10: "NZD_BOND_10Y.csv"},
    "CHF": {t: f"CHF_SPOT_{t}Y.csv" for t in range(1, 11)},
}
# v2.5: daily 10Y nominal published ahead of the full curve (SNB RSS, Date,Value,Source).
# Rows after the last curve date are NOWCAST: last fitted NS curve shifted in parallel by
# the observed 10Y change. Level factor only — an explicit, flagged approximation
# (QUALITY = …_NOWCAST_PARALLEL) that a real curve row replaces as soon as it is published.
NOWCAST_10Y = {"CHF": "CHF_NOM_10Y.csv"}
# Long-end daily for currencies whose repo CSVs stop short: fetched from the
# same primary source (last 5y slice) inside build_daily_panel().
DAILY_FRED_EXTRA = {
    "USD": {5: "DGS5", 10: "DGS10"},
}
# 25 Dec 2026 (owner's order): FRED republishes the Treasury par curve one or two sessions later, so the USD premium lagged the
# yield. FRED history stays; only Treasury days AFTER the last FRED day are added, with both tenors present, and only while
# the two sources agree on their common days (1242 of 1242 identical, 2022-2026). If the Treasury fails, FRED alone is used.
TREASURY_TAIL = {"USD": {5: "5 Yr", 10: "10 Yr"}}
TREASURY_CSV = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/"
                "{year}/all?type=daily_treasury_yield_curve&field_tdr_date_value={year}&page&_format=csv")


def treasury_tail(ccy, cols, today=None):
    want = TREASURY_TAIL.get(ccy)
    if not want or any(t not in cols or not len(cols[t]) for t in want):
        return cols
    try:
        today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
        last = min(cols[t].index[-1] for t in want)
        parts = []
        for year in sorted({last.year, today.year}):
            df = pd.read_csv(io.StringIO(_http_get(TREASURY_CSV.format(year=year), timeout=40)))
            if len(df):
                parts.append(df.set_index(pd.to_datetime(df["Date"], format="%m/%d/%Y"))[list(want.values())])
        ust = pd.concat(parts).apply(pd.to_numeric, errors="coerce").dropna().sort_index()
        ust = ust[~ust.index.duplicated(keep="last")]
        for t, name in want.items():
            both = pd.concat([cols[t], ust[name]], axis=1, keys=["fred", "ust"]).dropna().tail(20)
            if len(both) < 5 and last.year == today.year and today.dayofyear > 15:
                raise ValueError("fewer than 5 common days")
            if len(both) and (both["fred"] - both["ust"]).abs().max() > 0.005:
                raise ValueError(f"{name} differs from FRED on common days")
        new = ust[(ust.index > last) & (ust.index <= today)]
        new = new[((new > -4) & (new < 20)).all(axis=1)]
        if not len(new):
            return cols
        out = dict(cols)
        for t, name in want.items():
            old = cols[t]
            add = new[name]
            out[t] = pd.concat([old, add[~add.index.isin(old.index)]]).sort_index()
        print(f"    [{ccy}] FRED to {last.date()}; Treasury adds " + ", ".join(str(d.date()) for d in new.index))
        return out
    except Exception as e:                                         # noqa: BLE001
        print(f"::warning title=Treasury tail::{ccy}: {e}; FRED only")
        return cols


DAILY_SOURCE_EXTRA = {
    "CAD": {2:  lambda: fetch_valet_group("bond_yields_benchmark", "BD.CDN.2YR.DQ.YLD"),
            5:  lambda: fetch_valet_group("bond_yields_benchmark", "BD.CDN.5YR.DQ.YLD"),
            10: lambda: fetch_valet_group("bond_yields_benchmark", "BD.CDN.10YR.DQ.YLD")},
    "AUD": {2:  lambda: fetch_rba_xls(RBA_F2_DAILY, "FCMYGBAG2D"),
            3:  lambda: fetch_rba_xls(RBA_F2_DAILY, "FCMYGBAG3D"),
            5:  lambda: fetch_rba_xls(RBA_F2_DAILY, "FCMYGBAG5D"),
            10: lambda: fetch_rba_xls(RBA_F2_DAILY, "FCMYGBAG10D")},
}

# v2.6 (E1 §01-b, 2026-09-21): the daily 2Y that the panel already fetches for AUD/CAD is written out
# as Date,Value,Source so s01b.py can read Δ2Y from the SAME connector (no second downloader).
# Full fetched history (not the 5y slice). Never raises: a persistence problem must not touch the ACM.
PERSIST_EXTRA = {
    "CAD": {2: ("CAD_NOM_2Y.csv", "BoC Valet BD.CDN.2YR.DQ.YLD")},
    "AUD": {2: ("AUD_NOM_2Y.csv", "RBA F2 daily FCMYGBAG2D")},
}


def persist_extra(ccy, tenor, s, data_dir=None):
    """Side-write of an already-fetched daily series. Rules (E1 review, 2026-09-21):
    - validates BEFORE touching disk: ≥ 1 row, parseable dates, finite values, no all-NaN;
    - MERGES with the existing CSV (union of dates, fresh download wins on overlap) so a truncated or
      partial response never shortens the stored history;
    - an empty/invalid response leaves the last valid file intact and prints the failure;
    - never raises. Returns the number of rows written, 0 if nothing was written."""
    spec = PERSIST_EXTRA.get(ccy, {}).get(tenor)
    if spec is None:
        return 0
    fname, src = spec
    path = os.path.join(data_dir or DATA_DIR, fname)
    try:
        if s is None or len(s) == 0:
            raise ValueError("empty response")
        ser = pd.Series(pd.to_numeric(pd.Series(s.values, index=pd.to_datetime(s.index, errors="coerce")), errors="coerce"))
        ser = ser[ser.index.notna()]
        ser = ser[np.isfinite(ser.values.astype(float))]
        if len(ser) == 0:
            raise ValueError("no finite values")
        ser = ser.sort_index()
        ser = ser[~ser.index.duplicated(keep="last")]
        old = pd.Series(dtype=float)
        if os.path.isfile(path):
            try:
                df0 = pd.read_csv(path, comment="#")
                old = pd.Series(pd.to_numeric(df0["Value"], errors="coerce").values, index=pd.to_datetime(df0["Date"], errors="coerce"))
                old = old[old.index.notna() & np.isfinite(old.values.astype(float))]
            except Exception as e:                                         # noqa: BLE001
                print(f"  [persist] {fname}: existing file unreadable ({e}) — rebuilt from the download")
                old = pd.Series(dtype=float)
        merged = pd.concat([old, ser])
        merged = merged[~merged.index.duplicated(keep="last")].sort_index()
        out = pd.DataFrame({"Date": merged.index.strftime("%Y-%m-%d"),
                            "Value": np.round(merged.values.astype(float), 4), "Source": src})
        tmp = path + ".tmp"
        out.to_csv(tmp, index=False)
        os.replace(tmp, path)
        print(f"  [persist] {fname}: {len(out)} rows (+{len(ser)} downloaded, last {out['Date'].iloc[-1]}) ({src})")
        return len(out)
    except Exception as e:                                                 # noqa: BLE001
        print(f"  [persist] {fname}: NOT written — {e}; last valid file kept")
        return 0


# ============================================================== Nelson-Siegel
def ns_basis(taus, lam):
    taus = np.asarray(taus, dtype=float)
    x = taus / lam
    f1 = (1 - np.exp(-x)) / x
    f2 = f1 - np.exp(-x)
    return np.column_stack([np.ones_like(taus), f1, f2])


def ns_fit_panel(panel, grid_years):
    """Per-day NS fit (pooled lambda via grid search, closed-form OLS betas).
    panel: DataFrame T x tenors(years), percent. Returns (T x grid DataFrame, lambda)."""
    taus_obs = panel.columns.values.astype(float)
    Y = panel.values
    best = (None, np.inf)
    for lam in np.linspace(0.3, 5.0, 48):
        X = ns_basis(taus_obs, lam)
        beta, *_ = np.linalg.lstsq(X, Y.T, rcond=None)
        ssr = np.sum((Y.T - X @ beta) ** 2)
        if ssr < best[1]:
            best = (lam, ssr)
    lam = best[0]
    X = ns_basis(taus_obs, lam)
    beta, *_ = np.linalg.lstsq(X, Y.T, rcond=None)
    Xg = ns_basis(np.asarray(grid_years, dtype=float), lam)
    fitted = (Xg @ beta).T
    return pd.DataFrame(fitted, index=panel.index, columns=grid_years), lam


# ===================================================================== ACM core
def acm_estimate(y_monthly_dec, k=K, phi_adjust=None):
    """ACM three-step on month-end zero yields (decimal annual) on full grid.

    phi_adjust(Phi, n_transitions) is the B5 SHADOW hook. None — the default — leaves
    the published VAR, residuals and prices of risk unchanged.
    """
    mats = y_monthly_dec.columns.values.astype(int)
    Y = y_monthly_dec.values
    T = Y.shape[0]

    mu_y = Y.mean(axis=0)
    Yc = Y - mu_y
    U, S, Vt = np.linalg.svd(Yc, full_matrices=False)
    F = U[:, :k] * S[:k]

    r = Y[:, 0] / 12.0                                   # 1-month rate, per month
    Z = np.column_stack([np.ones(T), F])
    d, *_ = np.linalg.lstsq(Z, r, rcond=None)
    delta0, delta1 = d[0], d[1:]

    X0, X1 = F[:-1], F[1:]
    Zv = np.column_stack([np.ones(T - 1), X0])
    Phi_full, *_ = np.linalg.lstsq(Zv, X1, rcond=None)
    mu, Phi = Phi_full[0], Phi_full[1:].T
    # stationarity guard: clip eigenvalues of Phi to |eig| <= 0.995 — an explosive
    # estimated VAR makes the 120-month risk-neutral recursion diverge
    eigval, eigvec = np.linalg.eig(Phi)
    if np.max(np.abs(eigval)) > 0.995:
        scale = np.where(np.abs(eigval) > 0.995, 0.995 / np.abs(eigval), 1.0)
        Phi = np.real(eigvec @ np.diag(eigval * scale) @ np.linalg.inv(eigvec))
        print(f"    [ACM] Phi eigenvalue clip applied "
              f"(max |eig| was {np.max(np.abs(eigval)):.4f})")
    if phi_adjust is not None:
        # B5 SHADOW only. Residuals and prices of risk are rebuilt under the corrected Φ.
        # The published call (phi_adjust=None) still residuals against the OLS Φ_full above.
        Phi = np.real(np.asarray(phi_adjust(Phi, T - 1), dtype=float))
        eigval, eigvec = np.linalg.eig(Phi)
        if np.max(np.abs(eigval)) > 0.995:
            scale = np.where(np.abs(eigval) > 0.995, 0.995 / np.abs(eigval), 1.0)
            Phi = np.real(eigvec @ np.diag(eigval * scale) @ np.linalg.inv(eigvec))
        Phi_full = np.vstack([np.asarray(mu, dtype=float).reshape(1, -1), Phi.T])
    V = X1 - Zv @ Phi_full
    Sigma = (V.T @ V) / (T - 1)

    P = -(mats / 12.0) * Y
    idx = {int(n): j for j, n in enumerate(mats)}
    j_n = [idx[int(n)] for n in RX_MATS]
    j_nm = [idx[int(n) - 1] for n in RX_MATS]
    RX = P[1:, j_nm] - P[:-1, j_n] - r[:-1, None]

    Zr = np.column_stack([np.ones(T - 1), V, X0])
    coef, *_ = np.linalg.lstsq(Zr, RX, rcond=None)
    a = coef[0]
    beta = coef[1:1 + k]
    c = coef[1 + k:]
    E = RX - Zr @ coef
    sigma2 = np.mean(E ** 2)

    N = RX.shape[1]
    BstarSigma = np.array([beta[:, j] @ Sigma @ beta[:, j] for j in range(N)])
    bbT_inv = np.linalg.pinv(beta @ beta.T, rcond=1e-10)
    lam0 = bbT_inv @ beta @ (a + 0.5 * (BstarSigma + sigma2))
    lam1 = bbT_inv @ beta @ c.T

    return dict(mu=mu, Phi=Phi, Sigma=Sigma, sigma2=sigma2,
                delta0=delta0, delta1=delta1, lam0=lam0, lam1=lam1,
                mats=mats, k=k, pca_V=Vt[:k], pca_mu=mu_y)


def affine_yields(params, X, n_months, risk_neutral=False):
    """Affine recursion -> yield (decimal annual) at n_months for factor paths X (T x k)."""
    mu, Phi, Sigma = params["mu"], params["Phi"], params["Sigma"]
    d0, d1, s2 = params["delta0"], params["delta1"], params["sigma2"]
    lam0 = np.zeros_like(params["lam0"]) if risk_neutral else params["lam0"]
    lam1 = np.zeros_like(params["lam1"]) if risk_neutral else params["lam1"]
    k = params["k"]
    A = np.zeros(n_months + 1)
    B = np.zeros((n_months + 1, k))
    for n in range(1, n_months + 1):
        Bp = B[n - 1]
        A[n] = (A[n - 1] + Bp @ (mu - lam0)
                + 0.5 * (Bp @ Sigma @ Bp + s2) - d0)
        B[n] = Bp @ (Phi - lam1) - d1
    return -(A[n_months] + X @ B[n_months]) / (n_months / 12.0)


def factors_from_yields(params, y_grid_dec):
    """Project a yield panel on the LONG-SAMPLE PCA loadings (consistent demeaning)."""
    Yc = y_grid_dec.values - params["pca_mu"]
    return Yc @ params["pca_V"].T


# ==================================================================== IO helpers
def load_ohlcv(path):
    df = pd.read_csv(path)
    df["DATE"] = pd.to_datetime(df["DATE"].astype(str), format="%Y%m%d")
    return df.set_index("DATE")["CLOSE"].astype(float).sort_index()


def load_dv(fname):
    """Repo CSV in Date,Value (ISO) shape — RBNZ B2 local-fetch files. Full history."""
    path = os.path.join(DATA_DIR, fname)
    if not os.path.isfile(path):
        raise RuntimeError(f"{fname} missing in data/ (local B2 fetch not pushed yet)")
    df = pd.read_csv(path, comment="#")
    dcol = "Date" if "Date" in df.columns else df.columns[0]
    vcol = "Value" if "Value" in df.columns else df.columns[1]
    df[dcol] = pd.to_datetime(df[dcol].astype(str).str.slice(0, 10), errors="coerce")
    s = pd.to_numeric(df.set_index(dcol)[vcol], errors="coerce").dropna()
    s = s[~s.index.isna()].sort_index()
    print(f"    [repo {fname}] {len(s)} obs  {s.index[0].date()} → {s.index[-1].date()}")
    return s


def build_hist_panel(ccy):
    print(f"  [stage 1] fetching long history for {ccy}…")
    cols = {t: fn() for t, fn in sorted(HIST_SOURCES[ccy].items())}
    panel = pd.DataFrame(cols).sort_index().ffill(limit=FFILL_LIMIT).dropna()
    print(f"  history panel: tenors {list(panel.columns)}  "
          f"{panel.index[0].date()} → {panel.index[-1].date()}  ({len(panel)} daily obs)")
    return panel


def build_daily_panel(ccy):
    cols = {}
    for tenor, fname in sorted(DAILY_FILES.get(ccy, {}).items()):
        path = os.path.join(DATA_DIR, fname)
        if os.path.isfile(path):
            cols[tenor] = load_ohlcv(path)
        else:
            print(f"  [daily] missing {fname} — skipped")
    for tenor, sid in DAILY_FRED_EXTRA.get(ccy, {}).items():
        start = (pd.Timestamp.today() - pd.DateOffset(years=5)).strftime("%Y-%m-%d")
        cols[tenor] = fetch_fred(sid, start)
    cols = treasury_tail(ccy, cols)
    cutoff = pd.Timestamp.today() - pd.DateOffset(years=5)
    for tenor, fname in DAILY_DV_FILES.get(ccy, {}).items():          # v2.3 NZD
        s = load_dv(fname)
        cols[tenor] = s[s.index >= cutoff]
    for tenor, fn in DAILY_SOURCE_EXTRA.get(ccy, {}).items():
        s = fn()
        cols[tenor] = s[s.index >= cutoff]
        persist_extra(ccy, tenor, s)                                     # v2.6 (E1): side-write only
    raw = pd.DataFrame(cols).sort_index()
    # Official gaps stay gaps: drop any date with a missing tenor. Do not carry prints forward.
    panel = raw.dropna()
    # After dropna every remaining row is complete; tag_ffill stays a no-op on new runs.
    panel.attrs["ffilled"] = pd.Series(False, index=panel.index)
    print(f"  daily panel  : tenors {list(panel.columns)}  "
          f"{panel.index[0].date()} → {panel.index[-1].date()}  ({len(panel)} obs)")
    return panel


def tag_ffill(quality, dates, ffilled):
    """v2.7 (acta P-3): append _FFILL to the QUALITY of rows built on a carried-forward tenor
    (e.g. AUD: F1 bills daily, F2 bonds published weekly → Thu–Tue rows reuse Wednesday's bonds).
    Provenance only: Y10/RNY/TP are not touched."""
    if ffilled is None or not len(quality):
        return quality, 0
    mask = ffilled.reindex(dates).fillna(False).to_numpy(dtype=bool)
    out = quality.copy()
    out[mask] = np.array([q + "_FFILL" for q in out[mask]], dtype=object)
    return out, int(mask.sum())


# ====================================================================== pipeline
def run_currency(ccy):
    print(f"\n[{ccy}] ============================================================")
    # --- stage 1: estimate on long monthly history
    hist = build_hist_panel(ccy)
    grid_years = GRID_MONTHS / 12.0
    z_hist, lam_h = ns_fit_panel(hist, grid_years)
    z_hist_dec = z_hist / 100.0
    z_hist_dec.columns = GRID_MONTHS
    z_m = z_hist_dec.resample("ME").last().dropna()
    n_m = len(z_m)
    min_obs = MIN_OBS_OVERRIDE.get(ccy, MIN_OBS_MONTHLY)
    if n_m < min_obs:
        raise RuntimeError(f"{ccy}: {n_m} monthly obs < {min_obs} — refuse to "
                           f"estimate (small-sample TP is unreliable; see header)")
    flag = "OK" if n_m >= WARN_OBS_MONTHLY else ("SHORT_SAMPLE (documented exception, level low-confidence)"
                                                 if n_m < MIN_OBS_MONTHLY else "WARN (borderline sample)")
    print(f"  estimation sample: {n_m} month-end obs [{flag}]  NS lambda={lam_h:.2f}")
    params = acm_estimate(z_m)

    # in-sample fit sanity
    Fm = factors_from_yields(params, z_m)
    y10_in = affine_yields(params, Fm, 120) * 100
    obs10_in = z_m[120].values * 100
    fit_rmse = float(np.sqrt(np.mean((y10_in - obs10_in) ** 2)))
    print(f"  in-sample 10Y fit RMSE: {fit_rmse:.3f}pp "
          f"({'OK' if fit_rmse < 0.30 else 'REVIEW'})")

    # --- stage 2: apply to daily pipeline curve
    print(f"  [stage 2] applying loadings to daily curve…")
    daily = build_daily_panel(ccy)
    z_d, lam_d = ns_fit_panel(daily, grid_years)
    z_d_dec = z_d / 100.0
    z_d_dec.columns = GRID_MONTHS
    Fd = factors_from_yields(params, z_d_dec)
    # out-of-distribution guard: daily factors must live in the estimation
    # factor space, otherwise the decomposition extrapolates
    Fm_lo, Fm_hi = Fm.min(axis=0), Fm.max(axis=0)
    span = Fm_hi - Fm_lo
    ood = np.mean((Fd < Fm_lo - 0.25 * span) | (Fd > Fm_hi + 0.25 * span))
    if ood > 0.01:
        print(f"  [WARN] {ood:.1%} of daily factor obs outside estimation range — "
              f"history/daily source mismatch, review before trusting output")
    y10 = affine_yields(params, Fd, 120) * 100
    rny = affine_yields(params, Fd, 120, risk_neutral=True) * 100
    tp = y10 - rny

    # v2.4: provenance column (same shape the SYNTH proxy uses, so every reader can tell
    # a real fit from the proxy by value: /SYNTH/ = proxy, ACM_K3… = real). SHORT_SAMPLE
    # marks a documented exception (MIN_OBS_OVERRIDE) — level low-confidence.
    quality = np.array([f"ACM_K{K}" + ("_SHORT_SAMPLE" if n_m < MIN_OBS_MONTHLY else "") + f"_{n_m}m"] * len(y10), dtype=object)
    quality, n_ff = tag_ffill(quality, z_d.index, daily.attrs.get("ffilled"))
    if n_ff:
        tail = z_d.index[-1] if bool(daily.attrs["ffilled"].reindex([z_d.index[-1]]).fillna(False).iloc[0]) else None
        print(f"  ffill: {n_ff} daily rows tagged _FFILL" + (f" (incl. last row {tail.date()})" if tail is not None else ""))
    dates_out = z_d.index
    if ccy in NOWCAST_10Y:                                            # v2.5
        try:
            nom = load_dv(NOWCAST_10Y[ccy])
            extra = nom[nom.index > z_d.index[-1]]
            if len(extra):
                base = z_d_dec.iloc[-1].values
                base10 = base[119]                                     # 120-month node, decimal
                Zx = np.array([base + (v / 100.0 - base10) for v in extra.values])
                Fx = factors_from_yields(params, pd.DataFrame(Zx, index=extra.index, columns=GRID_MONTHS))
                y10 = np.concatenate([y10, affine_yields(params, Fx, 120) * 100])
                rny = np.concatenate([rny, affine_yields(params, Fx, 120, risk_neutral=True) * 100])
                tp = y10 - rny
                quality = np.concatenate([quality, np.array([f"ACM_K{K}_NOWCAST_PARALLEL"] * len(extra), dtype=object)])
                dates_out = z_d.index.append(extra.index)
                print(f"  nowcast: {len(extra)} daily rows after {z_d.index[-1].date()} from {NOWCAST_10Y[ccy]} (parallel shift, flagged)")
        except Exception as e:                                         # noqa: BLE001
            print(f"  [WARN] nowcast skipped: {e}")
    out = pd.DataFrame({"DATE": dates_out.strftime("%Y%m%d"),
                        "Y10_FIT": np.round(y10, 4),
                        "RNY10": np.round(rny, 4),
                        "TP10": np.round(tp, 4),
                        "QUALITY": quality})
    out_path = os.path.join(DATA_DIR, f"ACM_G8_{ccy}.csv")
    out.to_csv(out_path, index=False)

    obs10 = daily[10].iloc[-1] if 10 in daily.columns else float("nan")
    print(f"  latest: Y10_FIT {y10[-1]:.3f}% (obs 10Y {obs10:.3f}%)  "
          f"RNY10 {rny[-1]:.3f}%  TP10 {tp[-1]:.3f}%")
    print(f"  wrote : {out_path} ({len(out)} rows)")
    return out


def validate_us():
    out = run_currency("USD")
    ref = load_ohlcv(os.path.join(DATA_DIR, "ACM_TP_10Y.csv"))
    est = out.copy()
    est["DATE"] = pd.to_datetime(est["DATE"], format="%Y%m%d")
    est = est.set_index("DATE")["TP10"]
    both = pd.concat([est, ref], axis=1, keys=["est", "nyfed"]).dropna()
    corr_lvl = both["est"].corr(both["nyfed"])
    m = both.resample("ME").last().diff().dropna()
    corr_chg = m["est"].corr(m["nyfed"])
    offset = float((both["est"] - both["nyfed"]).mean())
    print(f"\n=== VALIDATION vs NY Fed ACM "
          f"({both.index[0].date()} → {both.index[-1].date()}, {len(both)} obs) ===")
    print(f"  corr (levels)          : {corr_lvl:.4f}")
    print(f"  corr (monthly changes) : {corr_chg:.4f}")
    print(f"  mean level offset      : {offset:+.3f}pp "
          f"(sample/K differences — expected, use Z-scores)")
    ok = corr_lvl >= 0.85 and corr_chg >= 0.60
    print(f"  RESULT: {'PASS — methodology validated, proceed to phase 1b' if ok else 'REVIEW — do not extend to other currencies yet'}")
    return ok


def main():
    args = sys.argv[1:]
    if "--validate-us" in args:
        sys.exit(0 if validate_us() else 1)
    ccys = [a.upper() for a in args if not a.startswith("-")] or list(HIST_SOURCES)
    failed = []
    for ccy in ccys:
        if ccy not in HIST_SOURCES:
            print(f"[{ccy}] not configured in v2 (see phase 1b/1c in header)")
            continue
        try:
            run_currency(ccy)
        except Exception as e:                                     # noqa: BLE001
            print(f"[{ccy}] FAILED: {e}")
            failed.append(ccy)
    print(f"\nSummary: {len(ccys) - len(failed)} OK, {len(failed)} failed of {len(ccys)}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
