"""
fetch_us_bills.py
=================
Scraper for US Treasury Constant Maturity yields (3M, 6M, 1Y, 2Y) from FRED.

Source:   FRED (Federal Reserve Economic Data, St. Louis Fed)
          Series sourced via H.15 Statistical Release (Federal Reserve Board)
Endpoint: https://fred.stlouisfed.org/graph/fredgraph.csv
Series:   DGS3MO, DGS6MO, DGS1, DGS2 (constant maturity, investment basis)

Format:   CSV with header "DATE,<SERIES_ID>" and rows "YYYY-MM-DD,value"
Note:     Missing values (weekends, holidays) appear as "." and are filtered.

Output:
    data/US_BILL_3M.csv  — 3-month T-bill constant maturity yield
    data/US_BILL_6M.csv  — 6-month T-bill constant maturity yield
    data/US_BILL_1Y.csv  — 1-year T-bill constant maturity yield
    data/US_BILL_2Y.csv  — 2-year T-note constant maturity yield

Why constant maturity (DGS*) vs discount basis (DTB*):
    Constant maturity series are quoted on investment basis (BEY), making them
    directly comparable with European bund yields, JGBs, gilts, etc. This is
    the institutional standard used by Bloomberg/Refinitiv terminals and
    required for cross-currency basis analysis. Discount basis (DTB3/DTB6) is
    only used for direct T-bill trading and is not unit-comparable across
    currencies.

Why three tenors (not just 3M):
    The XCCY basis term structure carries information per institutional
    research (Borio, McCauley, McGuire, Sushko — "Covered Interest Parity Lost",
    BIS Quarterly Review, Sept 2016):
      - 3M basis: captures short-term funding stress (interbank liquidity,
        year-end / quarter-end effects, Libor-OIS dynamics).
      - 6M basis: intermediate tenor, useful for synthetic curve smoothing.
      - 1Y basis: captures structural hedging demand (FX-hedged investment
        flows, ALM matching by insurance / pension funds).
    Having all three available at backfill time avoids the cost of partial
    history reconstruction in Phase 6 (synthetic sovereign curve).

License: FRED data is publicly available without API key for fredgraph endpoint.
         Source citation: Board of Governors of the Federal Reserve System (US),
         retrieved from FRED, Federal Reserve Bank of St. Louis.
         Treasury constant maturity data is from the H.15 Statistical Release.

Robustness (v2 — 2026-06-09):
    FRED endpoint exhibits intermittent Read timeouts from GitHub Actions
    runners (ubuntu-latest) during peak hours. Two production failures observed
    2026-06-09 with TIMEOUT_SECONDS=30. Fix: raise timeout to 90s and retry
    transient network errors up to 3 times with exponential backoff (0/5/15s).
    HTTPError (4xx/5xx) is NOT retried — that indicates a query-level bug.

Fallback (2026-12-19):
    FRED fredgraph.csv returned HTTP 403 (FAIL_ACCESS) from Actions while the
    official Daily Treasury Par Yield Curve already had 2026-12-18. If FRED
    fails for a tenor, the same constant-maturity yields are taken from
    home.treasury.gov (3 Mo / 6 Mo / 1 Yr / 2 Yr), same units (percent) and
    the same OHLCV CSV schema. Overlap vs published FRED history checked
    2026-12-19: 4992 observations, 0 mismatches.

Supplement (2026-12-22):
    FRED can answer HTTP 200 with a stale tail (DGS3MO/DGS6MO/DGS1/DGS2 still
    at 2026-12-18 while home.treasury.gov already published 2026-12-21). After
    a successful FRED fetch the official Daily Treasury Par Yield Curve is
    checked and only strictly newer valid dates (date > fred_max) are appended.
    FRED history is never overwritten. If the Treasury supplement fails, the
    FRED series is published unchanged and a warning is logged. No _FFILL and
    no invented sessions.
"""

import csv
import math
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import io as _io

sys.path.insert(0, str(Path(__file__).resolve().parent))
from g8common import ingest as _ingest  # noqa: E402  (lote 3B: HTTP con reintentos + publicación segura)

_ctx = None       # contexto de ingestión (lo crea main())
requests = None   # lo asigna main(): sustituto de requests.get basado en g8http
treasury_requests = None  # respaldo oficial home.treasury.gov (proveedor distinto de FRED)


# Constants
FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
TREASURY_CSV = (
    "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
    "daily-treasury-rates.csv/{year}/all?type=daily_treasury_yield_curve"
    "&field_tdr_date_value={year}&page&_format=csv"
)
HISTORY_YEARS = 5
TIMEOUT_SECONDS = 90
RETRY_ATTEMPTS = 4  # lote 3B: política de g8http (intento + 3 reintentos); solo aparece en mensajes
USER_AGENT = "g8-macro-pipeline/1.0 (https://github.com/sanderdayan1982/g8-macro-pipeline)"

# Tenor -> FRED series ID mapping
# All series: Treasury Constant Maturity Rate, Investment Basis (H.15)
BILL_SERIES = {
    "3M": "DGS3MO",  # engine basis for USD/EUR/CAD/AUD
    "6M": "DGS6MO",  # engine basis for GBP
    "1Y": "DGS1",    # engine basis for JPY
    "2Y": "DGS2",    # engine basis for CHF (Confederation short-end is 2Y minimum)
}

# Official Treasury par yield curve columns (same CMT concept as DGS*)
TREASURY_COLUMNS = {
    "3M": "3 Mo",
    "6M": "6 Mo",
    "1Y": "1 Yr",
    "2Y": "2 Yr",
}

# Same bounds as sources/plausibility_inherit.csv (SOFR for 3M/6M, CAD_NOM_2Y for 1Y/2Y).
TREASURY_PLAUS = {
    "3M": {"min": -1.0, "max": 10.0, "max_jump": 0.35},
    "6M": {"min": -1.0, "max": 10.0, "max_jump": 0.35},
    "1Y": {"min": -1.0, "max": 15.0, "max_jump": 1.0},
    "2Y": {"min": -1.0, "max": 15.0, "max_jump": 1.0},
}

# Output filenames
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "data"
OUTPUT_NAMES = {
    "3M": "US_BILL_3M.csv",
    "6M": "US_BILL_6M.csv",
    "1Y": "US_BILL_1Y.csv",
    "2Y": "US_BILL_2Y.csv",
}


# lote 3B: _request_with_retry eliminado — g8http reintenta (1+3, 10/40/90 s, Retry-After).


def fetch_fred_series(
    series_id: str,
    date_from: datetime,
    date_to: datetime,
) -> list[tuple[str, float]]:
    """
    Fetch a single FRED series via fredgraph CSV endpoint.

    Returns list of (date_str_YYYYMMDD, value) tuples sorted ascending.
    Missing observations (FRED "." marker) are filtered out.
    """
    params = {
        "id": series_id,
        "cosd": date_from.strftime("%Y-%m-%d"),
        "coed": date_to.strftime("%Y-%m-%d"),
    }
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/csv",
    }

    response = requests.get(
        FRED_URL,
        params=params,
        headers=headers,
        timeout=TIMEOUT_SECONDS,
    )
    response.raise_for_status()

    text = response.text
    if not text or "DATE" not in text.upper():
        raise ValueError(
            f"FRED response empty or missing CSV header for {series_id}"
        )

    reader = csv.reader(text.splitlines())
    header = next(reader, None)
    if not header or len(header) < 2:
        raise ValueError(f"FRED CSV header malformed for {series_id}")

    rows: list[tuple[str, float]] = []
    for raw_row in reader:
        if len(raw_row) < 2:
            continue

        date_str = raw_row[0].strip()
        value_str = raw_row[1].strip()

        if not date_str or not value_str or value_str == ".":
            # FRED uses "." for missing values (weekends, holidays)
            continue

        try:
            date_obj = datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError:
            continue

        try:
            value = float(value_str)
        except ValueError:
            continue

        rows.append((date_obj.strftime("%Y%m%d"), value))

    rows.sort(key=lambda r: r[0])
    return rows


def parse_treasury_csv(text: str, column: str) -> list[tuple[str, float]]:
    """CSV oficial Daily Treasury Par Yield Curve → [(YYYYMMDD, yield_pct)]."""
    if not text or "Date" not in text.splitlines()[0]:
        raise ValueError("Treasury CSV empty or missing Date header")
    reader = csv.DictReader(text.splitlines())
    fields = reader.fieldnames or []
    if "Date" not in fields or column not in fields:
        raise ValueError("Treasury CSV missing column %s (header: %s)" % (column, fields[:8]))
    rows: list[tuple[str, float]] = []
    for raw in reader:
        date_str = (raw.get("Date") or "").strip()
        value_str = (raw.get(column) or "").strip()
        if not date_str or not value_str or value_str.upper() in {"N/A", "NA", "."}:
            continue
        try:
            date_obj = datetime.strptime(date_str, "%m/%d/%Y")
        except ValueError:
            try:
                date_obj = datetime.strptime(date_str, "%Y-%m-%d")
            except ValueError:
                continue
        try:
            value = float(value_str)
        except ValueError:
            continue
        rows.append((date_obj.strftime("%Y%m%d"), value))
    rows.sort(key=lambda r: r[0])
    return rows


def fetch_treasury_series(
    tenor: str,
    date_from: datetime,
    date_to: datetime,
    cache: dict,
) -> list[tuple[str, float]]:
    """Descarga la curva Treasury de cada año de la ventana y extrae un tenor."""
    column = TREASURY_COLUMNS[tenor]
    headers = {"User-Agent": USER_AGENT, "Accept": "text/csv"}
    by_date: dict[str, float] = {}
    for year in range(date_from.year, date_to.year + 1):
        if year not in cache:
            url = TREASURY_CSV.format(year=year)
            response = treasury_requests.get(url, headers=headers, timeout=TIMEOUT_SECONDS)
            response.raise_for_status()
            cache[year] = response.text
        for date_str, value in parse_treasury_csv(cache[year], column):
            by_date[date_str] = value
    lo = date_from.strftime("%Y%m%d")
    hi = date_to.strftime("%Y%m%d")
    rows = [(d, v) for d, v in sorted(by_date.items()) if lo <= d <= hi]
    return rows


def _finite_yield(value) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def treasury_yield_ok(tenor: str, value, prev: float | None = None) -> bool:
    """Sanity checks for an official Treasury CMT print: finite, percent range, jump."""
    parsed = _finite_yield(value)
    if parsed is None:
        return False
    bounds = TREASURY_PLAUS[tenor]
    if parsed < bounds["min"] or parsed > bounds["max"]:
        return False
    if prev is not None and abs(parsed - prev) > bounds["max_jump"]:
        return False
    return True


def supplement_fred_with_treasury(
    fred_rows: list[tuple[str, float]],
    treasury_rows: list[tuple[str, float]],
    tenor: str,
) -> list[tuple[str, float]]:
    """Keep FRED history; append only strictly newer valid Treasury observations."""
    if not fred_rows:
        return list(treasury_rows or [])
    by_date = {date_str: value for date_str, value in fred_rows}
    fred_max = max(by_date)
    prev = by_date[fred_max]
    for date_str, value in sorted(treasury_rows or [], key=lambda row: row[0]):
        if date_str <= fred_max or date_str in by_date:
            continue
        parsed = _finite_yield(value)
        if parsed is None or not treasury_yield_ok(tenor, parsed, prev):
            continue
        by_date[date_str] = parsed
        prev = parsed
    return [(date_str, by_date[date_str]) for date_str in sorted(by_date)]


def write_csv(rows: list[tuple[str, float]], output_path: Path) -> None:
    """Write rows to OHLCV format CSV (O=H=L=C for daily rates, V=0)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["DATE", "OPEN", "HIGH", "LOW", "CLOSE", "VOLUME"])
        for date_str, value in rows:
            v = f"{value:.4f}"
            writer.writerow([date_str, v, v, v, v, "0"])


def render_csv(rows) -> bytes:
    """Mismo formato byte a byte que write_csv, en memoria (lote 3B)."""
    f = _io.StringIO(newline="")
    writer = csv.writer(f)
    writer.writerow(["DATE", "OPEN", "HIGH", "LOW", "CLOSE", "VOLUME"])
    for date_str, value in rows:
        v = f"{value:.4f}"
        writer.writerow([date_str, v, v, v, v, "0"])
    return f.getvalue().encode("utf-8")


def main() -> int:
    global requests, treasury_requests, _ctx
    _ctx = _ingest.Ingest('fetch_us_bills')
    requests = _ctx.requests(provider='fred')
    treasury_requests = _ctx.requests(provider='treasury')
    today = datetime.utcnow()
    date_from = today - timedelta(days=365 * HISTORY_YEARS)

    print(f"Fetching US T-bills from {date_from.date()} to {today.date()}")
    print(f"Tenors: {list(BILL_SERIES.keys())}")
    print()

    successes = 0
    failures = 0
    treasury_cache: dict = {}

    for tenor, series_id in BILL_SERIES.items():
        output_path = OUTPUT_DIR / OUTPUT_NAMES[tenor]
        print(f"[{tenor}] FRED series: {series_id}")

        rows = None
        source = "FRED"
        fred_error = None
        try:
            rows = fetch_fred_series(series_id, date_from, today)
            if not rows:
                fred_error = "No rows returned from FRED"
                rows = None
        except requests.HTTPError as exc:
            fred_error = "FRED HTTP error: %s" % exc
        except requests.RequestException as exc:
            fred_error = "FRED network error after %s attempts: %s" % (RETRY_ATTEMPTS, exc)
        except Exception as exc:
            fred_error = "fetch failed: %s" % exc

        if rows is None:
            print(f"[{tenor}] AVISO: {fred_error}; respaldo Treasury Daily Par Yield Curve",
                  file=sys.stderr)
            try:
                rows = fetch_treasury_series(tenor, date_from, today, treasury_cache)
                source = "Treasury"
            except Exception as exc:
                print(f"[{tenor}] ERROR: FRED and Treasury failed: {fred_error}; Treasury: {exc}",
                      file=sys.stderr)
                failures += 1
                continue
            if not rows:
                print(f"[{tenor}] ERROR: No rows returned from FRED or Treasury", file=sys.stderr)
                failures += 1
                continue
            _ctx.degraded("%s: FRED unavailable (%s); official Treasury fallback %s latest %s=%.4f"
                          % (OUTPUT_NAMES[tenor], fred_error, TREASURY_COLUMNS[tenor],
                             rows[-1][0], rows[-1][1]))
        else:
            fred_latest = rows[-1][0]
            try:
                supplement_from = datetime.strptime(fred_latest, "%Y%m%d")
                treasury_rows = fetch_treasury_series(
                    tenor, supplement_from, today, treasury_cache
                )
                merged = supplement_fred_with_treasury(rows, treasury_rows, tenor)
                if merged[-1][0] > fred_latest:
                    print(
                        f"[{tenor}] FRED latest {fred_latest}; supplemented official "
                        f"Treasury {TREASURY_COLUMNS[tenor]} through {merged[-1][0]}="
                        f"{merged[-1][1]:.4f}%"
                    )
                    source = "FRED+Treasury"
                rows = merged
            except Exception as exc:
                print(
                    f"[{tenor}] AVISO: Treasury supplement failed ({exc}); "
                    f"keeping FRED latest {fred_latest}",
                    file=sys.stderr,
                )

        _rep = _ctx.publish(output_path.name, render_csv(rows), retain_from=date_from.strftime("%Y%m%d"))
        print(f"[{tenor}] {_rep['status']}: {len(rows)} filas descargadas para {output_path.name} — {_rep.get('detail', '')}")
        print(f"        Source:   {source}")
        print(f"        Latest:   {rows[-1][0]} = {rows[-1][1]:.4f}%")
        print(f"        Earliest: {rows[0][0]} = {rows[0][1]:.4f}%")
        print()
        successes += 1

    print(f"Summary: {successes} OK, {failures} failed (of {len(BILL_SERIES)} total)")

    # Exit code: 0 if all succeeded, 1 if any failed
    # This semantic allows partial-success runs to be visible in Actions
    return _ctx.finish(0 if failures == 0 else 1)


if __name__ == "__main__":
    sys.exit(main())
