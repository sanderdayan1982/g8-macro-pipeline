"""
fetch_bis_policy.py
===================
Generic scraper for G8 central bank policy rates from BIS SDMX RESTful API.

Source:   BIS Data Portal — Central Bank Policy Rates (CBPOL)
Endpoint: https://stats.bis.org/api/v1/data/WS_CBPOL/D.{COUNTRY}/all?format=csv
Dataflow: WS_CBPOL (Central Bank Policy Rates)
Key:      D.{COUNTRY} (Daily frequency, ISO 2-letter country code)
Format:   CSV with full SDMX metadata columns + observations

Origin:   BIS retrieves official policy rates directly from each central bank.
          BIS is the institutional intermediary; data is central-bank-sourced.

Usage:
    python scripts/fetch_bis_policy.py GB     # BoE Bank Rate     -> data/GB_POLICY.csv
    python scripts/fetch_bis_policy.py JP     # BoJ Policy Rate   -> data/JP_POLICY.csv
    python scripts/fetch_bis_policy.py CH     # SNB Policy Rate   -> data/CH_POLICY.csv
    python scripts/fetch_bis_policy.py AU     # RBA Cash Rate     -> data/AU_POLICY.csv

Output:
    data/{COUNTRY}_POLICY.csv  — Policy rate in OHLCV format

License: BIS Terms of permitted use of BIS statistics (data.bis.org/help/legal).
         BIS statistics may be used for analytical/research purposes with attribution.

Notes:
    - This scraper consolidates 4 missing G8 policy rates into a single,
      maintainable script (was previously planned as 4 separate scrapers).
    - NZD OCR is fetched by the existing fetch_bis_ocr.py (same BIS dataflow,
      country code 'NZ'). Kept separate to preserve backward compatibility.
    - USD, EUR, CAD policy rates are NOT fetched here — they are already
      available natively in TradingView feeds (FRED:IORB, ECON:EUDIR, ECON:CAINTR).
    - BIS API v2 does not expose WS_CBPOL yet (verified 2026-05-27 returns 500).
      v1 is the stable endpoint for this dataset.
"""

import csv
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

import io

sys.path.insert(0, str(Path(__file__).resolve().parent))
from g8common import ingest as _ingest  # noqa: E402  (lote 3: HTTP con reintentos + publicación segura)
from g8common import policy_decisions as _pd  # noqa: E402  (Acta P-1: decisiones verificadas por delante del BIS)
from g8common import bis_bulk as _bulk
from g8common import cb_direct as _cb  # noqa: E402  (Acta P-4: banco central directo por delante del BIS)

requests = None   # lo asigna main(): sustituto de requests.get basado en g8http


# ─────────────────────────────────────────────────────────────────────────────
# CONFIG
# ─────────────────────────────────────────────────────────────────────────────

SUPPORTED_COUNTRIES = {
    "GB": "BoE Bank Rate (UK)",
    "JP": "BoJ Policy Balance Rate (Japan)",
    "CH": "SNB Policy Rate (Switzerland)",
    "AU": "RBA Cash Rate Target (Australia)",
}

BIS_URL_TEMPLATE = "https://stats.bis.org/api/v1/data/WS_CBPOL/D.{country}/all"
OUTPUT_TEMPLATE = "data/{country}_POLICY.csv"

HISTORY_YEARS = 5
TIMEOUT_SECONDS = 60
USER_AGENT = "g8-macro-pipeline/1.0 (https://github.com/sanderdayan1982/g8-macro-pipeline)"

TIME_PERIOD_COL = "TIME_PERIOD"
OBS_VALUE_COL = "OBS_VALUE"
OBS_STATUS_COL = "OBS_STATUS"


# ─────────────────────────────────────────────────────────────────────────────
# FETCH
# ─────────────────────────────────────────────────────────────────────────────

def fetch_bis_policy_rate(
    country: str,
    date_from: datetime,
    date_to: datetime,
) -> list[tuple[str, float]]:
    """
    Fetch daily policy rate for a single country from BIS SDMX REST API v1.
    """
    url = BIS_URL_TEMPLATE.format(country=country)
    # t374u: sin startPeriod la API v1 responde 200 con 0 bytes (24-nov-2026); con la fecha inicial de la
    # ventana que ya usa el script devuelve la serie. La ventana y el filtro de fechas no cambian.
    params = {"format": "csv", "startPeriod": date_from.strftime("%Y-%m-%d")}
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/csv",
    }

    response = requests.get(
        url,
        params=params,
        headers=headers,
        timeout=TIMEOUT_SECONDS,
    )
    response.raise_for_status()

    text = response.text
    if not text or "TIME_PERIOD" not in text:
        raise ValueError(
            f"BIS response for {country} empty or missing CSV header. "
            "API may have changed."
        )

    reader = csv.DictReader(text.splitlines())
    if not reader.fieldnames:
        raise ValueError(f"BIS CSV for {country}: no header row detected")

    if TIME_PERIOD_COL not in reader.fieldnames or OBS_VALUE_COL not in reader.fieldnames:
        raise ValueError(
            f"BIS CSV for {country}: expected columns {TIME_PERIOD_COL!r} and "
            f"{OBS_VALUE_COL!r} not found. Got: {reader.fieldnames}"
        )

    rows: list[tuple[str, float]] = []
    for row_dict in reader:
        time_period = (row_dict.get(TIME_PERIOD_COL) or "").strip()
        obs_value = (row_dict.get(OBS_VALUE_COL) or "").strip()
        obs_status = (row_dict.get(OBS_STATUS_COL) or "").strip().upper()

        if not time_period or not obs_value:
            continue

        if obs_status == "M" or obs_value.upper() == "NAN":
            continue

        try:
            date_obj = datetime.strptime(time_period, "%Y-%m-%d")
        except ValueError:
            continue

        if date_obj < date_from or date_obj > date_to:
            continue

        try:
            value = float(obs_value)
        except ValueError:
            continue

        rows.append((date_obj.strftime("%Y%m%d"), value))

    rows.sort(key=lambda r: r[0])
    return rows


# ─────────────────────────────────────────────────────────────────────────────
# WRITE
# ─────────────────────────────────────────────────────────────────────────────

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
    """Mismo formato byte a byte que write_csv, en memoria (lote 3)."""
    f = io.StringIO(newline="")
    writer = csv.writer(f)
    writer.writerow(["DATE", "OPEN", "HIGH", "LOW", "CLOSE", "VOLUME"])
    for date_str, value in rows:
        v = f"{value:.4f}"
        writer.writerow([date_str, v, v, v, v, "0"])
    return f.getvalue().encode("utf-8")


# ─────────────────────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────────────────────

def main() -> int:
    global requests
    _ctx = _ingest.Ingest('fetch_bis_policy')
    requests = _bulk.api_requests(_ctx)
    if len(sys.argv) != 2:
        print("Usage: python fetch_bis_policy.py <COUNTRY_CODE>", file=sys.stderr)
        print(f"Supported codes: {', '.join(SUPPORTED_COUNTRIES.keys())}", file=sys.stderr)
        return 2

    country = sys.argv[1].upper()

    if country not in SUPPORTED_COUNTRIES:
        print(f"ERROR: Unsupported country code '{country}'", file=sys.stderr)
        print(f"Supported codes: {', '.join(SUPPORTED_COUNTRIES.keys())}", file=sys.stderr)
        return 2

    _ctx.rename("fetch_bis_policy_" + country)
    label = SUPPORTED_COUNTRIES[country]
    today = datetime.utcnow()
    date_from = today - timedelta(days=365 * HISTORY_YEARS)

    output_path = (
        Path(__file__).resolve().parent.parent
        / OUTPUT_TEMPLATE.format(country=country)
    )

    print(f"Fetching {label} from {date_from.date()} to {today.date()}")
    print(f"BIS Dataflow: WS_CBPOL / D.{country} (Daily, {country})")

    try:
        decisions = _pd.load(_ctx.root)
    except _pd.DecisionError as exc:
        print(f"ERROR: policy_decisions.csv inválido: {exc}", file=sys.stderr)
        decisions = []

    bis_rc = 0
    try:
        rows = fetch_bis_policy_rate(country, date_from, today)
        if not rows:
            raise ValueError(f"No {country} policy rows returned from BIS")
    except requests.HTTPError as exc:
        print(f"ERROR: BIS HTTP error for {country}: {exc}", file=sys.stderr)
        rows, bis_rc = None, 1
    except requests.RequestException as exc:
        print(f"ERROR: BIS network error for {country}: {exc}", file=sys.stderr)
        rows, bis_rc = None, 1
    except Exception as exc:
        print(f"ERROR: {country} policy fetch failed: {exc}", file=sys.stderr)
        rows, bis_rc = None, 1

    if rows is None:
        _bulk.mark_api_down()                 # los demás pasos BIS del job harán un solo intento
    published = _pd.read_published(os.path.join(_ctx.root, 'data', output_path.name))
    # t374u: el CSV publicado mezcla filas del BIS con filas del banco central directo (Acta P-4: RBA F1 / BoE
    # IADB) y decisiones verificadas (Acta P-1), que van por delante del BIS. Que lo publicado sea más reciente
    # que la API no prueba que la API vaya atrasada: solo se consulta el bulk oficial y el respaldo se activa
    # (DEGRADED) si el propio BIS (bulk) va por delante de la API. Filas no BIS más recientes no degradan.
    if rows is None or (published and rows[-1][0] < published[-1][0]):
        try:
            response = _ctx.requests(provider='bis', max_attempts=1).get(_bulk.URL, timeout=60)
            backup = _bulk.parse(response.content, country, date_from.date().isoformat(), today.date().isoformat())
            if rows is not None and backup[-1][0] <= rows[-1][0]:
                print('BIS bulk: último %s, la API está al día (último %s); las filas posteriores de lo publicado '
                      'no son del BIS (banco central directo / decisiones): sin respaldo'
                      % (backup[-1][0], rows[-1][0]))
            else:
                overlap = _bulk.verify_overlap(backup, published)
                bulk_last = backup[-1][0]
                if published and backup[-1][0] < published[-1][0]:
                    backup = backup + [r for r in published if r[0] > backup[-1][0]]
                if rows is None:
                    _ctx.degraded('BIS API failed; official WS_CBPOL bulk fallback verified on %d observations'
                                  % overlap)
                else:
                    _ctx.degraded('API BIS por detrás del bulk (API %s, bulk %s); respaldo WS_CBPOL bulk '
                                  'verificado en %d observaciones' % (rows[-1][0], bulk_last, overlap))
                rows = backup
                print('BIS bulk fallback: %d observations; latest %s' % (len(rows), rows[-1][0]))
        except Exception as exc:
            if rows is None:
                _ctx.fail('BIS bulk fallback unavailable: %s' % exc)

    # Acta P-4: banco central directo (RBA F1 / BoE IADB) donde Actions llega, DESPUÉS del BIS (el BIS conserva su
    # presupuesto y sus reintentos) y con un solo intento. Caída → aviso, se sigue con BIS + decisiones.
    direct = []
    if country in _cb.SOURCES:
        try:
            direct = _cb.fetch(country, _ctx.requests(provider={"AU": "rba", "GB": "boe"}[country], max_attempts=1).get,
                               date_from, today)
            print(f"Banco central directo: {_cb.SOURCES[country]} · {len(direct)} obs · último "
                  f"{direct[-1][0] if direct else '—'} = {direct[-1][1] if direct else float('nan'):.4f}%")
        except Exception as exc:                                      # noqa: BLE001
            print(f"AVISO: fuente directa {_cb.SOURCES[country]} no disponible ({exc}); sigue BIS + decisiones",
                  file=sys.stderr)
            direct = []

    def _with_direct(base):
        if not direct:
            return base
        merged, ahead, fixed, dwarns = _cb.merge(base, direct, country)
        for w in dwarns:
            print(f"AVISO: {w}", file=sys.stderr)
        if ahead:
            print(f"Banco central por delante del BIS/CSV (último {base[-1][0] if base else '—'}): +{ahead} filas "
                  f"hasta {merged[-1][0]} = {merged[-1][1]:.4f}%")
        return merged

    if rows is None:
        # Acta P-1: BIS caído → último CSV publicado + decisiones verificadas. El fallo del BIS sigue en rc=1.
        published = _pd.read_published(os.path.join(_ctx.root, "data", output_path.name))
        rows = _with_direct(published)
        rows, added, warns = _pd.apply(rows, country, decisions, today.date())
        for w in warns:
            print(f"AVISO: {w}", file=sys.stderr)
        if added or rows != published:
            _rep = _ctx.publish(output_path.name, render_csv(rows), retain_from=date_from.strftime("%Y%m%d"))
            print(f"Publicación {output_path.name} (BIS caído; banco central / decisión verificada): {_rep['status']} "
                  f"{_rep.get('detail', '')} · último {rows[-1][0]} = {rows[-1][1]:.4f}%")
        return _ctx.finish(bis_rc)

    bis_last = rows[-1]
    rows = _with_direct(rows)
    rows, added, warns = _pd.apply(rows, country, decisions, today.date())
    for w in warns:
        print(f"AVISO: {w}", file=sys.stderr)
    if added:
        print(f"Decisión verificada por delante del BIS/banco central (último BIS {bis_last[0]} = {bis_last[1]:.4f}%): "
              f"+{added} filas hasta {rows[-1][0]} = {rows[-1][1]:.4f}%")

    _rep = _ctx.publish(output_path.name, render_csv(rows), retain_from=date_from.strftime("%Y%m%d"))

    print(f"Publicación {output_path.name}: {_rep['status']} {_rep.get('detail', '')}")
    print(f"Descarga: {len(rows)} filas para {output_path.name}")
    print(f"     Latest:   {rows[-1][0]} = {rows[-1][1]:.4f}%")
    print(f"     Earliest: {rows[0][0]} = {rows[0][1]:.4f}%")
    return _ctx.finish(0)


if __name__ == "__main__":
    sys.exit(main())
