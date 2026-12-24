#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
real_yields_g8.py v1.1 — Market real yields & breakevens (G8)
=============================================================
10Y real yields observed in inflation-linked sovereign markets, plus the
implied breakeven (BE10 = nominal 10Y - real 10Y). Pure market data — no
estimation stage (unlike acm_g8.py).

METHOD NOTE (documented tradeoff)
---------------------------------
The OIS - inflation-swap construction is NOT feasible with open sources:
ILS quotes live behind LSEG/Bloomberg/ICE paywalls in every G8 currency
(the ECB itself sources its ILS charts from LSEG). The freely published
alternative is linker-market real yields (TIPS / index-linked gilts /
indexed Bunds / RRBs / indexed AGS). Known caveat: linker real yields
embed a liquidity premium vs swaps. Mitigation: consume as Z-scores and
deltas (system standard) where a slowly-varying premium cancels out.

Coverage v1
-----------
  USD  FRED DFII10 (10Y TIPS real) + DGS10           CLEAN   cross-check: T10YIE
  GBP  BoE IADB IUDMRZC (10Y real ZC) + IUDMNZC      CLEAN   cross-check: IUDMIZC
  EUR  Bundesbank BBSIS indexed-Bund 10Y real        PROXY   label: DE_CORE
  CAD  BoC Valet RRB long-term real return bond      PROXY   label: LT_TENOR (~30Y)
  AUD  RBA F2 indexed AGS 10Y                        PROXY   label: THIN_MARKET
  NZD  RBNZ B2 inflation-indexed bonds (local fetch) PROXY   label: THIN_MARKET (v1.1)
       REAL10 = IIB yield interpolated to a 10Y constant maturity across the
       listed maturities (data/NZD_IIB_<year>.csv); NOM10 = NZD_BOND_10Y.csv
  JPY / CHF                                          N/A     no open daily linker/BEI feed

Outputs (data/):  RY_G8_<CCY>.csv  columns: DATE,NOM10,REAL10,BE10  (percent)
The QUALITY label per currency is printed to the run log and embedded in the
CSV header comment line.

Usage
-----
  python3 scripts/real_yields_g8.py                 # all configured
  python3 scripts/real_yields_g8.py USD GBP         # subset

Sanity gates (per currency, printed as VALIDATION block):
  - identity BE10 == NOM10 - REAL10 (exact by construction)
  - range: REAL10 in [-4, +6]%, BE10 in [-2, +6]%
  - staleness: last obs <= 7 calendar days old (WARN otherwise)
  - cross-check vs independent published series where available
    (gate: corr >= 0.95 and mean |diff| <= 0.15pp -> PASS)

requirements.txt: numpy, pandas, openpyxl, xlrd (all already present).
"""

import glob
import io
import os
import sys
import json
import time
import urllib.request

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from g8common import legacy as _g8legacy  # noqa: E402  (F7: HTTP común)
import pandas as pd

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
if not os.path.isdir(DATA_DIR):
    DATA_DIR = "data"

UA = {"User-Agent": "Mozilla/5.0 (g8-macro-pipeline real_yields_g8/1.0)"}
START = "2003-01-01"          # TIPS 10Y constant-maturity starts 2003 on FRED


# ============================================================== HTTP / fetchers
def _http_get(url, timeout=90, retries=3, headers=None):
    """F7 (2026-09-24): g8http debajo — sin reintentos de 4xx, Retry-After respetado, TLS verificado,
    presupuesto del script. `retries` se conserva por compatibilidad de firma (la política es la de g8http)."""
    return _g8legacy.http_get_text(url, timeout=timeout, headers={**UA, **(headers or {})},
                                   budget_obj=_g8legacy.budget('real_yields_g8', 600))


def fetch_fred(series_id, start=START):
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


_BOE_CACHE = {}

def fetch_boe(code):
    """BoE IADB: nominal/real/implied-inflation 10Y zero-coupon + spares."""
    key = "GBP_RY"
    if key not in _BOE_CACHE:
        today = pd.Timestamp.today().strftime("%d/%b/%Y")
        codes = "IUDMNZC,IUDMRZC,IUDMIZC"
        url = ("https://www.bankofengland.co.uk/boeapps/database/"
               "_iadb-fromshowcolumns.asp?csv.x=yes"
               f"&Datefrom=01/Jan/2003&Dateto={today}"
               f"&SeriesCodes={codes}&CSVF=TN&UsingCodes=Y&VPD=Y&VFD=N")
        raw = _http_get(url)
        df = pd.read_csv(io.StringIO(raw))
        df.columns = [c.strip() for c in df.columns]
        df[df.columns[0]] = pd.to_datetime(df[df.columns[0]],
                                           format="%d %b %Y", errors="coerce")
        df = df.dropna(subset=[df.columns[0]]).set_index(df.columns[0])
        for c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
        _BOE_CACHE[key] = df.sort_index()
        print(f"    [BoE IADB] {list(df.columns)}  {len(df)} rows")
    return _BOE_CACHE[key][code].dropna()


_VALET_CACHE = {}

def fetch_valet_group(group, series_id):
    if group not in _VALET_CACHE:
        url = (f"https://www.bankofcanada.ca/valet/observations/group/{group}/csv"
               f"?start_date={START}")
        raw = _http_get(url)
        pos = raw.find('"OBSERVATIONS"')
        df = pd.read_csv(io.StringIO(raw[pos:].split("\n", 1)[1]))
        df.columns = [c.strip().strip('"') for c in df.columns]
        df["date"] = pd.to_datetime(df["date"])
        _VALET_CACHE[group] = df.set_index("date")
    s = pd.to_numeric(_VALET_CACHE[group][series_id], errors="coerce").dropna()
    print(f"    [Valet {series_id}] {len(s)} obs  "
          f"{s.index[0].date()} → {s.index[-1].date()}")
    return s.sort_index()


_RBA_CACHE = {}

def fetch_rba_xls(urls, series_candidates):
    """RBA table -> first series candidate found ('Series ID' or 'Mnemonic',
    any column, any sheet). On miss, logs the available indexed-bond IDs."""
    key = tuple(urls)
    if key not in _RBA_CACHE:
        content, last = None, None
        for url in urls:
            try:
                content = _g8legacy.http_get_bytes(url, timeout=90, headers=UA,
                                                   budget_obj=_g8legacy.budget('real_yields_g8', 600))   # F7
                print(f"    [RBA] using {url}")
                break
            except Exception as e:                                 # noqa: BLE001
                last = e
                print(f"    [RBA] {url} failed ({e}) — trying next candidate")
        if content is None:
            raise RuntimeError(f"all RBA candidates failed: {urls} :: {last}")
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
                break
        if df is None:
            raise RuntimeError("no 'Series ID'/'Mnemonic' row found in any sheet")
        _RBA_CACHE[key] = df
    df = _RBA_CACHE[key]
    for sid in series_candidates:
        if sid in df.columns:
            s = pd.to_numeric(df[sid], errors="coerce").dropna()
            print(f"    [RBA {sid}] {len(s)} obs  "
                  f"{s.index[0].date()} → {s.index[-1].date()}")
            return s.sort_index()
    avail = [c for c in df.columns if "GBAGI" in str(c) or "FCMY" in str(c)]
    raise RuntimeError(f"none of {series_candidates} in table; available: {avail}")


def _parse_bbk_download_csv(raw):
    """Bundesbank /rest/download CSV: metadata header lines, then date,value rows.
    Handles comma or semicolon separators; values with '.' decimals (lang=en)."""
    import re
    rows = []
    for ln in raw.splitlines():
        m = re.match(r"^(\d{4}-\d{2}-\d{2})[,;]([^,;]*)", ln)
        if m:
            rows.append((m.group(1), m.group(2).strip().strip('"')))
    if not rows:
        raise RuntimeError("no date rows found in download CSV")
    df = pd.DataFrame(rows, columns=["DATE", "VAL"])
    df["DATE"] = pd.to_datetime(df["DATE"])
    s = pd.to_numeric(df.set_index("DATE")["VAL"].replace(".", np.nan),
                      errors="coerce").dropna()
    return s.sort_index()


def fetch_bbk(key_candidates, label):
    """Bundesbank BBSIS. Primary: /rest/download/ route (same endpoint as the
    website download button). Fallback: /rest/data/ with SDMX-CSV Accept
    header. On total miss, logs per-key errors for one-cycle diagnosis."""
    for k in key_candidates:
        # route 1: download
        try:
            url = (f"https://api.statistiken.bundesbank.de/rest/download/BBSIS/"
                   f"{k}?format=csv&lang=en")
            s = _parse_bbk_download_csv(_http_get(url, retries=1))
            s = s[s.index >= START]
            if len(s) > 100:
                print(f"    [BBk {label}] key OK (download): {k}")
                print(f"    [BBk {label}] {len(s)} obs  "
                      f"{s.index[0].date()} → {s.index[-1].date()}")
                return s
            print(f"    [BBk {label}] {k} (download): only {len(s)} obs — next route")
        except Exception as e:                                     # noqa: BLE001
            print(f"    [BBk {label}] {k} (download) failed: {e}")
        # route 2: SDMX-CSV
        try:
            url = (f"https://api.statistiken.bundesbank.de/rest/data/BBSIS/"
                   f"{k}?startPeriod={START}&detail=dataonly")
            raw = _http_get(url, retries=1, headers={
                "Accept": "application/vnd.sdmx.data+csv;version=1.0.0"})
            df = pd.read_csv(io.StringIO(raw))
            cols = {c.upper(): c for c in df.columns}
            tcol, vcol = cols.get("TIME_PERIOD"), cols.get("OBS_VALUE")
            if tcol and vcol:
                df[tcol] = pd.to_datetime(df[tcol], errors="coerce")
                s = pd.to_numeric(df.set_index(tcol)[vcol],
                                  errors="coerce").dropna().sort_index()
                if len(s) > 100:
                    print(f"    [BBk {label}] key OK (sdmx-csv): {k}")
                    print(f"    [BBk {label}] {len(s)} obs  "
                          f"{s.index[0].date()} → {s.index[-1].date()}")
                    return s
            print(f"    [BBk {label}] {k} (sdmx-csv): unusable response — next key")
        except Exception as e:                                     # noqa: BLE001
            print(f"    [BBk {label}] {k} (sdmx-csv) failed: {e}")
    raise RuntimeError(f"{label}: no Bundesbank key/route combination worked "
                       f"(per-key errors logged above)")


# ======================================================= per-currency builders
BBK_NOM_10Y = ["D.I.ZAR.ZI.EUR.S1311.B.A604.R10XX.R.A.A._Z._Z.A"]   # verified
# EUR real key: auto-discovered at run time (see discover_bbk_real). Once the
# log prints "SELECTED", hardcode that key here to skip discovery:
BBK_REAL_10Y_KNOWN = None   # e.g. "D.I.ZAR.XX.EUR.S1311.B.A604.R10XX.R.A.A._Z._Z.A"
RBA_F2_DAILY = ["https://www.rba.gov.au/statistics/tables/xls/f02d.xlsx",
                "https://www.rba.gov.au/statistics/tables/xls/f02d.xls"]


# p24dic0500: FRED DGS10/DFII10 puede ir un día por detrás de la curva oficial
# home.treasury.gov (p. ej. 24-dic: FRED hasta 22-dic, Tesoro ya con 23-dic).
# Mismo criterio que PR #201 para US_BILL_*: se conserva el histórico FRED y solo se
# añaden observaciones del Tesoro estrictamente posteriores, y únicamente si ese día
# tiene a la vez nominal 10Y y real 10Y oficiales (nunca se rellena ni se interpola).
TREASURY_CSV = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
                "daily-treasury-rates.csv/{year}/all?type={kind}&field_tdr_date_value={year}&page&_format=csv")


def _treasury_curve(kind, column, year):
    import csv as _csv
    from datetime import datetime as _dt
    url = TREASURY_CSV.format(year=year, kind=kind)
    raw = _http_get(url)
    lines = raw.splitlines()
    if not lines or "Date" not in lines[0]:
        raise ValueError("Treasury CSV vacío o sin cabecera Date")
    reader = _csv.DictReader(lines)
    if column not in (reader.fieldnames or []):
        raise ValueError("Treasury CSV sin columna %s" % column)
    out = {}
    for row in reader:
        d = (row.get("Date") or "").strip()
        v = (row.get(column) or "").strip()
        if not d or not v or v.upper() in {"N/A", "NA", "."}:
            continue
        try:
            ts = pd.Timestamp(_dt.strptime(d, "%m/%d/%Y"))
            val = float(v)
        except ValueError:
            continue
        if np.isfinite(val) and -4.0 <= val <= 20.0:
            out[ts] = val
    return pd.Series(out, dtype=float).sort_index()


def supplement_usd_with_treasury(nom, real, today=None):
    """Añade a nom/real solo fechas del Tesoro posteriores al último día común FRED."""
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    common = nom.index.intersection(real.index)
    if len(common) == 0:
        return nom, real
    fred_max = common.max()
    years = sorted({fred_max.year, today.year})
    t_nom, t_real = {}, {}
    for y in years:
        t_nom.update(_treasury_curve("daily_treasury_yield_curve", "10 Yr", y).to_dict())
        t_real.update(_treasury_curve("daily_treasury_real_yield_curve", "10 YR", y).to_dict())
    add = sorted(d for d in (set(t_nom) & set(t_real)) if fred_max < d <= today)
    if not add:
        print(f"    [USD] FRED hasta {fred_max.date()}; Tesoro sin observación posterior")
        return nom, real
    nom = pd.concat([nom, pd.Series({d: t_nom[d] for d in add})]).sort_index()
    real = pd.concat([real, pd.Series({d: t_real[d] for d in add})]).sort_index()
    nom = nom[~nom.index.duplicated(keep="first")]
    real = real[~real.index.duplicated(keep="first")]
    print(f"    [USD] FRED hasta {fred_max.date()}; suplemento oficial Tesoro 10Y: "
          + ", ".join(f"{d.date()} nom={t_nom[d]:.2f} real={t_real[d]:.2f}" for d in add))
    return nom, real


def build_usd():
    nom = fetch_fred("DGS10")
    real = fetch_fred("DFII10")
    xchk = fetch_fred("T10YIE")
    try:
        nom, real = supplement_usd_with_treasury(nom, real)
    except Exception as e:                                         # noqa: BLE001
        print(f"    [USD] suplemento Tesoro no disponible ({type(e).__name__}: {e}); se mantiene FRED")
    return nom, real, xchk, "CLEAN", "TIPS constant-maturity (FRED; suplemento Tesoro si FRED va por detrás)"


def build_gbp():
    nom = fetch_boe("IUDMNZC")
    real = fetch_boe("IUDMRZC")
    xchk = fetch_boe("IUDMIZC")
    return nom, real, xchk, "CLEAN", "Index-linked gilts ZC (BoE; RPI basis)"


def build_eur():
    if not BBK_REAL_10Y_KNOWN:
        raise RuntimeError(
            "EUR real key PENDING — one-time manual lookup required:\n"
            "      1. Open bundesbank.de statistics portal (Statistik-Portal)\n"
            "      2. Search: 'inflationsindexierte Bundeswertpapiere Realrenditen'\n"
            "      3. Open the 10-year real yield daily series\n"
            "      4. Copy the displayed BBSIS series key into BBK_REAL_10Y_KNOWN\n"
            "      (key not present in any public Bundesbank API documentation;\n"
            "       SDMX wildcards unsupported — verified 2026-06-11)")
    nom = fetch_bbk(BBK_NOM_10Y, "EUR nominal 10Y")
    real = fetch_bbk([BBK_REAL_10Y_KNOWN], "EUR real 10Y")
    return nom, real, None, "PROXY_DE_CORE", "Indexed Bunds (Bundesbank; DE core, not EA)"


# Pata nominal propia del breakeven cuando el linker no es de 10 años (CAD). NOM10 queda comparable con las demás
# divisas; REAL10 y BE10 siguen siendo de la misma curva larga (LONG − RRB) y así se etiquetan.
BE_NOMINAL_LEG = {}


def build_cad():
    # Hasta el 24-dic-2026 NOM10 era BD.CDN.LONG (~30 años, 4.17) comparado con el 10Y de EE. UU.; el 10Y oficial
    # era 3.73. Mismo grupo Valet, vencimiento correcto: el que ya usa acm_g8.py.
    nom = fetch_valet_group("bond_yields_benchmark", "BD.CDN.10YR.DQ.YLD")
    BE_NOMINAL_LEG["CAD"] = fetch_valet_group("bond_yields_benchmark", "BD.CDN.LONG.DQ.YLD")
    real = fetch_valet_group("bond_yields_benchmark", "BD.CDN.RRB.DQ.YLD")
    return nom, real, None, "PROXY_LT_TENOR", "NOM10 = 10Y benchmark; REAL10/BE10 = RRB long-term ~30Y, not 10Y (BoC)"


def build_aud():
    nom = fetch_rba_xls(RBA_F2_DAILY, ["FCMYGBAG10D"])
    real = fetch_rba_xls(RBA_F2_DAILY,
                         ["FCMYGBAGI10D", "FCMYGBAGID", "FCMYGBAGI10"])
    return nom, real, None, "PROXY_THIN_MARKET", "Indexed AGS (RBA; thin linker market)"


def _load_dv(fname):
    """Repo CSV Date,Value (ISO) — RBNZ B2 local-fetch files."""
    path = os.path.join(DATA_DIR, fname)
    if not os.path.isfile(path):
        raise RuntimeError(f"{fname} missing in data/ (local B2 fetch v1.4 not pushed yet)")
    df = pd.read_csv(path, comment="#")
    df["Date"] = pd.to_datetime(df["Date"].astype(str).str.slice(0, 10), errors="coerce")
    s = pd.to_numeric(df.set_index("Date")["Value"], errors="coerce").dropna()
    return s[~s.index.isna()].sort_index()


def build_nzd():
    """v1.1 — NZ inflation-indexed bonds from RBNZ B2 (data/NZD_IIB_<year>.csv, one per
    maturity, written by fetch_nzd_b2.py v1.4 on the operator's Mac). The 10Y constant-
    maturity real yield is linearly interpolated, on each date, between the two listed
    IIBs bracketing 10 years-to-maturity (NZ IIBs mature 20 September); if 10Y lies
    outside the listed range the nearest bond is used (flat extrapolation, flagged)."""
    import glob, re
    files = sorted(glob.glob(os.path.join(DATA_DIR, "NZD_IIB_*.csv")))
    if not files:
        raise RuntimeError("no data/NZD_IIB_<year>.csv — run fetch_nzd_b2.py v1.4 on the Mac (--list to pin IIB columns)")
    cols = {}
    for f in files:
        m = re.search(r"NZD_IIB_(\d{4})", os.path.basename(f))
        if m:
            cols[int(m.group(1))] = _load_dv(os.path.basename(f))
    panel = pd.DataFrame(cols).sort_index()
    years = sorted(panel.columns)
    real = []
    for d, row in panel.iterrows():
        avail = [(y, row[y]) for y in years if pd.notna(row[y])]
        if not avail:
            real.append(np.nan); continue
        ttm = [(pd.Timestamp(year=y, month=9, day=20) - d).days / 365.25 for y, _ in avail]
        pts = sorted(zip(ttm, [v for _, v in avail]))
        if len(pts) == 1 or 10 <= pts[0][0]:
            real.append(pts[0][1]); continue
        if 10 >= pts[-1][0]:
            real.append(pts[-1][1]); continue
        lo = max(p for p in pts if p[0] <= 10)
        hi = min(p for p in pts if p[0] > 10)
        w = (10 - lo[0]) / (hi[0] - lo[0])
        real.append(lo[1] + w * (hi[1] - lo[1]))
    real = pd.Series(real, index=panel.index, name="REAL10").dropna()
    nom = _load_dv("NZD_BOND_10Y.csv")
    print(f"    [NZD IIB] maturities {years}  {real.index[0].date()} → {real.index[-1].date()}  ({len(real)} obs)")
    return nom, real, None, "PROXY_THIN_MARKET", f"NZ IIB {years} interpolated to 10Y (RBNZ B2 local fetch; thin linker market)"


BUILDERS = {"USD": build_usd, "GBP": build_gbp, "EUR": build_eur,
            "CAD": build_cad, "AUD": build_aud, "NZD": build_nzd}
STALE_DAYS = {"AUD": 12, "NZD": 10}   # RBA F2 weekly cadence; NZD local fetch may skip a day
NOT_AVAILABLE = {"JPY": "no open daily JGBi BEI feed (MoF publishes PDFs only)",
                 "CHF": "no CHF linker market"}


# ====================================================================== runner
def run_currency(ccy):
    print(f"\n[{ccy}] ============================================================")
    nom, real, xchk, quality, desc = BUILDERS[ccy]()
    df = pd.concat([nom, real], axis=1, keys=["NOM10", "REAL10"]).dropna()
    if ccy in BE_NOMINAL_LEG:
        df["BE10"] = BE_NOMINAL_LEG[ccy].reindex(df.index) - df["REAL10"]
        df = df.dropna()
    else:
        df["BE10"] = df["NOM10"] - df["REAL10"]

    # --- sanity gates
    issues = []
    if not df["REAL10"].between(-4, 6).all():
        issues.append(f"REAL10 out of [-4,6]: "
                      f"[{df['REAL10'].min():.2f},{df['REAL10'].max():.2f}]")
    if not df["BE10"].between(-2, 6).all():
        issues.append(f"BE10 out of [-2,6]: "
                      f"[{df['BE10'].min():.2f},{df['BE10'].max():.2f}]")
    stale_limit = STALE_DAYS.get(ccy, 7)
    age = (pd.Timestamp.today() - df.index[-1]).days
    if age > stale_limit:
        issues.append(f"stale: last obs {age}d old (limit {stale_limit}d)")

    # --- independent cross-check (where a second published series exists)
    if xchk is not None:
        both = pd.concat([df["BE10"], xchk], axis=1, keys=["calc", "pub"]).dropna()
        corr = both["calc"].corr(both["pub"])
        mad = float((both["calc"] - both["pub"]).abs().mean())
        ok = corr >= 0.95 and mad <= 0.15
        print(f"  cross-check BE10 calc vs published: corr {corr:.4f}, "
              f"mean|diff| {mad:.3f}pp -> {'PASS' if ok else 'REVIEW'}")
        if not ok:
            issues.append("cross-check REVIEW")

    out = pd.DataFrame({"DATE": df.index.strftime("%Y%m%d"),
                        "NOM10": np.round(df["NOM10"].values, 4),
                        "REAL10": np.round(df["REAL10"].values, 4),
                        "BE10": np.round(df["BE10"].values, 4)})
    out_path = os.path.join(DATA_DIR, f"RY_G8_{ccy}.csv")
    with open(out_path, "w") as f:
        f.write(f"# QUALITY={quality} | {desc} | generated by real_yields_g8.py\n")
        out.to_csv(f, index=False)

    print(f"  latest : NOM10 {df['NOM10'].iloc[-1]:.3f}%  "
          f"REAL10 {df['REAL10'].iloc[-1]:.3f}%  BE10 {df['BE10'].iloc[-1]:.3f}%")
    print(f"  quality: {quality} — {desc}")
    print(f"  gates  : {'ALL PASS' if not issues else 'ISSUES: ' + '; '.join(issues)}")
    print(f"  wrote  : {out_path} ({len(out)} rows)")
    return not issues


def main():
    args = [a.upper() for a in sys.argv[1:] if not a.startswith("-")]
    default = [c for c in BUILDERS if c != "EUR" or BBK_REAL_10Y_KNOWN]
    ccys = args or default
    failed, warned = [], []
    for ccy in ccys:
        if ccy == "GBP":
            # Same official BoE 10Y spot curves; atomic publication with history preservation.
            # Do not let the old IADB writer overwrite a newer workbook observation.
            import fetch_gbp_real
            if fetch_gbp_real.main():
                failed.append(ccy)
            continue
        if ccy in NOT_AVAILABLE:
            print(f"\n[{ccy}] N/A in v1 — {NOT_AVAILABLE[ccy]}")
            continue
        if ccy not in BUILDERS:
            print(f"\n[{ccy}] not configured")
            continue
        if ccy == "NZD" and not args and not glob.glob(os.path.join(DATA_DIR, "NZD_IIB_*.csv")):
            # v1.1: silent-but-loud skip until the Mac fetch v1.4 has pushed the IIB files —
            # not a red step (the dashboard keeps the manual BE constant meanwhile)
            print("\n[NZD] PENDING — no data/NZD_IIB_<year>.csv yet (fetch_nzd_b2.py v1.4 on the Mac); "
                  "skipped, manual BE constant stays in force")
            continue
        try:
            if not run_currency(ccy):
                warned.append(ccy)
        except Exception as e:                                     # noqa: BLE001
            print(f"[{ccy}] FAILED: {e}")
            failed.append(ccy)
    n = len([c for c in ccys if c in BUILDERS])
    print(f"\nSummary: {n - len(failed)} OK ({len(warned)} with warnings), "
          f"{len(failed)} failed of {n}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
