"""
fetch_tona.py
=============
Scraper for TONA (Tokyo Overnight Average rate) from Bank of Japan.

Source:   Bank of Japan — Time-Series Data Search REST API v1
Endpoint: https://www.stat-search.boj.or.jp/api/v1/getDataCode
Updated:  Daily (verified empirically 2026-05-31, LAST_UPDATE: 20260529)

History of this scraper:
    The previous version of this scraper used two legacy endpoints:
        - Primary:  /stat/data/STRDCLUCON.json
        - Fallback: /ssi/cgi-bin/famecgi2 (CGI legacy)
    Both endpoints returned HTML error pages ("Page cannot be displayed")
    after the BoJ migrated to a new REST API. The new API uses a different
    URL structure and JSON schema.

API parameters:
    db          = "FM01"           ← Financial Markets 01 database
    code        = "STRDCLUCON"     ← Call Rate, Uncollateralized Overnight, Average Daily
    format      = "json"
    lang        = "en"
    startDate   = "YYYYMM"          (monthly range, not daily)
    endDate     = "YYYYMM"

Full series code in BoJ portal: FM01'STRDCLUCON
    - "FM01" is the database (passed as `db=` parameter)
    - "STRDCLUCON" is the series code (passed as `code=` parameter)
    - The apostrophe + db prefix in the portal display is NOT used in the API

Response schema (verified empirically with real JSON):
    {
      "STATUS": 200,                       # int, not string
      "RESULTSET": [
        {
          "SERIES_CODE": "STRDCLUCON",
          "VALUES": {
            "SURVEY_DATES": [20260401, ...],   # int YYYYMMDD
            "VALUES": [0.728, null, 0.727, ...] # float or null
          }
        }
      ]
    }

    - Dates come as integers in YYYYMMDD format (not strings)
    - Values come as floats in percent (e.g. 0.728 = 0.728%)
    - null indicates no trading day (weekend, holiday)
    - Both arrays have same length and index correspondence

Output:
    data/TONA.csv  — daily TONA in OHLCV format

License: Bank of Japan public statistics. The BoJ Time-Series Data Search
         is publicly accessible and supports programmatic access via this
         documented REST API.
"""

import csv
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import io

sys.path.insert(0, str(Path(__file__).resolve().parent))
from g8common import ingest as _ingest  # noqa: E402  (lote 3: HTTP con reintentos + publicación segura)

requests = None   # lo asigna main(): sustituto de requests.get basado en g8http
_API_LAST_UPDATE = [None]   # LAST_UPDATE (YYYYMMDD) de la última respuesta de la API Time-Series


# Constants
BOJ_URL = "https://www.stat-search.boj.or.jp/api/v1/getDataCode"
DB_CODE = "FM01"
SERIES_CODE = "STRDCLUCON"
HISTORY_YEARS = 5
TIMEOUT_SECONDS = 45
USER_AGENT = "xccy-g8/1.0 (https://github.com/sanderdayan1982/xccy-g8)"

OUTPUT_FILENAME = "TONA.csv"
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "data"


def _fetch_month_range(
    start_yyyymm: str,
    end_yyyymm: str,
) -> list[tuple[str, float]]:
    """
    Fetch TONA data for the given monthly range.

    Returns list of (YYYYMMDD_str, value_percent) tuples, only for days that
    have non-null values. Sorted ascending by date.
    """
    params = {
        "format": "json",
        "lang": "en",
        "db": DB_CODE,
        "code": SERIES_CODE,
        "startDate": start_yyyymm,
        "endDate": end_yyyymm,
    }
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}

    response = requests.get(BOJ_URL, params=params, headers=headers, timeout=TIMEOUT_SECONDS)
    response.raise_for_status()

    try:
        data = response.json()
    except json.JSONDecodeError as exc:
        raise ValueError(f"BoJ API returned non-JSON response: {exc}")

    _rs = data.get("RESULTSET")
    _API_LAST_UPDATE[0] = _rs[0].get("LAST_UPDATE") if isinstance(_rs, list) and _rs and isinstance(_rs[0], dict) else None
    # API status check (note: STATUS is an integer, not a string)
    status = data.get("STATUS")
    if status != 200:
        message = data.get("MESSAGE", "(no message)")
        msgid = data.get("MESSAGEID", "(no id)")
        raise ValueError(f"BoJ API error: STATUS={status}, MESSAGE={message}, ID={msgid}")

    # Extract the series from RESULTSET (not DATA_INF.SERIES as some docs suggest)
    resultset = data.get("RESULTSET")
    if not resultset or not isinstance(resultset, list):
        raise ValueError(f"BoJ API: missing or empty RESULTSET (got {type(resultset).__name__})")

    # Find the matching series (defensive: always look up by SERIES_CODE)
    series = None
    for s in resultset:
        if s.get("SERIES_CODE") == SERIES_CODE:
            series = s
            break

    if series is None:
        codes_found = [s.get("SERIES_CODE") for s in resultset]
        raise ValueError(
            f"BoJ API: expected SERIES_CODE={SERIES_CODE!r}, got {codes_found}"
        )

    # Values are nested: RESULTSET[i].VALUES.SURVEY_DATES and .VALUES
    values_obj = series.get("VALUES")
    if not isinstance(values_obj, dict):
        raise ValueError(
            f"BoJ API: expected SERIES.VALUES to be dict, got {type(values_obj).__name__}"
        )

    survey_dates = values_obj.get("SURVEY_DATES", [])
    values_arr = values_obj.get("VALUES", [])

    if not survey_dates or not values_arr:
        raise ValueError(
            f"BoJ API: empty SURVEY_DATES ({len(survey_dates)}) or "
            f"VALUES ({len(values_arr)}) arrays"
        )

    if len(survey_dates) != len(values_arr):
        raise ValueError(
            f"BoJ API: array length mismatch: "
            f"SURVEY_DATES={len(survey_dates)} vs VALUES={len(values_arr)}"
        )

    rows: list[tuple[str, float]] = []
    for raw_date, raw_value in zip(survey_dates, values_arr):
        # Skip null values (weekends, holidays)
        if raw_value is None:
            continue

        # Date comes as integer YYYYMMDD (e.g. 20260401)
        date_str = str(raw_date)
        if len(date_str) != 8:
            continue

        # Validate it's a real date (defensive)
        try:
            datetime.strptime(date_str, "%Y%m%d")
        except ValueError:
            continue

        try:
            value = float(raw_value)
        except (TypeError, ValueError):
            continue

        rows.append((date_str, value))

    rows.sort(key=lambda r: r[0])
    return rows


def fetch_tona(
    date_from: datetime,
    date_to: datetime,
) -> list[tuple[str, float]]:
    """
    Fetch TONA data spanning [date_from, date_to].

    BoJ API takes monthly range (YYYYMM), so we request the entire range
    in a single call. The API handles spans of up to ~6 years cleanly.
    """
    start_yyyymm = date_from.strftime("%Y%m")
    end_yyyymm = date_to.strftime("%Y%m")

    return _fetch_month_range(start_yyyymm, end_yyyymm)


# t607u/t612u (8-dic-2026): la API Time-Series del BoJ (fuente principal) carga el dato de un día un día
# hábil DESPUÉS de que el BoJ lo publique: el BoJ publica el resultado final del día T hacia las 10:00 JST
# de T+1 (fichero «Final results» del día), y la API lo incorpora a la mañana siguiente. Ejemplo real:
# el 8-dic el BoJ ya había publicado el final del 7-dic (md20261207.xlsx), pero la API acababa en el 4-dic.
# Complemento: para los días hábiles posteriores al último de la API (como mucho FINAL_LOOKBACK_DAYS
# naturales atrás), se lee el fichero oficial «Final results» de ese día. Si aún no existe (404, festivo),
# se omite sin error. Cuando la API trae el día, manda la API (mismo valor oficial).
FINAL_RELEASE_URL = "https://www.boj.or.jp/en/statistics/market/short/mutan/d_release/md/{y}/md{ymd}.xlsx"
FINAL_LOOKBACK_DAYS = 10
JST = timedelta(hours=9)


def final_release_candidates(last_api: str, now_utc: datetime) -> list[str]:
    """Días L-V con last_api < día < hoy (JST) y dentro de FINAL_LOOKBACK_DAYS. El final de hoy sale mañana."""
    today_jst = (now_utc + JST).date()
    out = []
    for k in range(FINAL_LOOKBACK_DAYS, 0, -1):
        d = today_jst - timedelta(days=k)
        ymd = d.strftime("%Y%m%d")
        if d.weekday() < 5 and ymd > last_api:
            out.append(ymd)
    return out


def parse_final_release(content: bytes, ymd: str):
    """Media («Average») del fichero oficial de resultados finales del día ymd, o None si no cuadra."""
    import openpyxl
    from datetime import date as _date
    try:
        wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception:  # noqa: BLE001  (no es un xlsx: p. ej. página de error)
        return None
    d = _date(int(ymd[:4]), int(ymd[4:6]), int(ymd[6:]))
    title_ok, avg = False, None
    for ws in wb.worksheets:
        for row in ws.iter_rows(values_only=True):
            cells = [c for c in row if c is not None]
            for i, c in enumerate(cells):
                if isinstance(c, str):
                    t = " ".join(c.split())
                    if "Final results" in t and ("%s %d " % (d.strftime("%B"), d.day)) in (t + " "):
                        title_ok = True
                    if t.endswith("Average") and avg is None:
                        nums = [x for x in cells[i + 1:] if isinstance(x, (int, float)) and not isinstance(x, bool)]
                        if nums:
                            avg = float(nums[0])
    if not title_ok or avg is None or not (-5.0 < avg < 20.0):
        return None
    return avg


def fetch_final_releases(days, getter) -> dict:
    """{YYYYMMDD: valor} de los ficheros oficiales «Final results» de esos días (los que existan y cuadren)."""
    out = {}
    for ymd in days:
        url = FINAL_RELEASE_URL.format(y=ymd[:4], ymd=ymd)
        try:
            resp = getter(url, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT_SECONDS)
            if getattr(resp, "status_code", 200) != 200:
                continue
            content = resp.content
        except Exception as exc:  # noqa: BLE001  (404 = aún no publicado / festivo)
            cls = getattr(exc, "g8cls", None)
            if cls != "NO_PUBLICATION":
                print(f"    Final release {ymd}: no disponible ({cls or type(exc).__name__})")
            continue
        val = parse_final_release(content, ymd)
        if val is None:
            print(f"    Final release {ymd}: fichero sin el formato esperado, omitido")
            continue
        out[ymd] = val
    return out


SOURCE_API = "boj_api"
SOURCE_FINAL = "boj_final_results"
SOURCE_FILENAME = "TONA_source.csv"        # data/_ingest/derived_provenance/TONA_source.csv
SOURCE_REL_DIR = "data/_ingest/derived_provenance"
CONTROL_BUSINESS_DAYS = 5


def api_announces_newer(last_api: str, last_update) -> bool:
    """True si la API declara una actualización (LAST_UPDATE) posterior a su última observación: puede haber un
    fichero «Final results» nuevo. Sin LAST_UPDATE no se consulta el complemento (comportamiento anterior)."""
    if last_update in (None, ""):
        return False
    lu = str(last_update)
    return len(lu) == 8 and lu.isdigit() and lu > last_api


def recent_api_days(api_days, n=CONTROL_BUSINESS_DAYS):
    return list(api_days)[-n:]


def read_sources(path: Path) -> dict:
    out = {}
    if not path.exists():
        return out
    with path.open(newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            out[r["DATE"]] = r["SOURCE"]
    return out


def render_sources(rows, sources: dict) -> bytes:
    """Fuente de cada día de la serie. Un día que ya trae la API es boj_api (la API manda)."""
    f = io.StringIO(newline="")
    w = csv.writer(f)
    w.writerow(["DATE", "SOURCE"])
    for d, _ in rows:
        w.writerow([d, sources.get(d, SOURCE_API)])
    return f.getvalue().encode("utf-8")


def control_sources(api_rows, final_vals: dict, prev_series: dict, prev_sources: dict):
    """Compara, con tolerancia 0, los días que trae la API y para los que hay «Final results» (descargado ahora o
    incorporado antes como complemento). Devuelve (comprobados, discrepancias)."""
    api = dict(api_rows)
    checked, bad = [], []
    for d, fv in sorted(final_vals.items()):
        if d in api:
            checked.append(d)
            if round(float(api[d]), 4) != round(float(fv), 4):
                bad.append((d, float(api[d]), float(fv)))
    for d, src in sorted(prev_sources.items()):
        if src == SOURCE_FINAL and d in api and d in prev_series and d not in final_vals:
            checked.append(d)
            if round(float(api[d]), 4) != round(float(prev_series[d]), 4):
                bad.append((d, float(api[d]), float(prev_series[d])))
    return checked, bad


def read_series(path: Path) -> dict:
    out = {}
    if not path.exists():
        return out
    with path.open(newline="", encoding="utf-8") as fh:
        rd = csv.reader(fh)
        next(rd, None)
        for r in rd:
            if len(r) >= 5:
                try:
                    out[r[0]] = float(r[4])
                except ValueError:
                    continue
    return out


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


def main() -> int:
    global requests
    _ctx = _ingest.Ingest('fetch_tona')
    requests = _ctx.requests(provider='boj', validate=_ingest.boj_status)
    today = datetime.utcnow()
    date_from = today - timedelta(days=365 * HISTORY_YEARS)

    print(f"Fetching TONA from {date_from.date()} to {today.date()}")
    print(f"Source: BoJ Time-Series Data Search REST API v1")
    print(f"Database: {DB_CODE}, Series: {SERIES_CODE}")
    print(
        f"Monthly range: {date_from.strftime('%Y%m')} to {today.strftime('%Y%m')}"
    )
    print()

    try:
        rows = fetch_tona(date_from, today)
    except requests.HTTPError as exc:
        print(f"ERROR: BoJ HTTP error: {exc}", file=sys.stderr)
        return _ctx.finish(1)
    except requests.RequestException as exc:
        print(f"ERROR: BoJ network error: {exc}", file=sys.stderr)
        return _ctx.finish(1)
    except Exception as exc:
        print(f"ERROR: TONA fetch failed: {exc}", file=sys.stderr)
        return _ctx.finish(1)

    if not rows:
        print("ERROR: No rows returned", file=sys.stderr)
        return _ctx.finish(1)

    # t608u (8-dic-2026): complemento «Final results» SOLO si la API declara una actualización posterior a su
    # última observación; control de fuentes con tolerancia 0; fuente de cada día en SOURCE_FILENAME.
    prov_dir = OUTPUT_DIR / "_ingest" / "derived_provenance"
    src_path = prov_dir / SOURCE_FILENAME
    series_path = OUTPUT_DIR / OUTPUT_FILENAME
    prev_sources = read_sources(src_path)
    prev_series = read_series(series_path)
    api_days = [d for d, _ in rows]
    sources = {d: SOURCE_API for d in api_days}
    final_vals = {}
    if api_announces_newer(api_days[-1], _API_LAST_UPDATE[0]):
        _rel = _ctx.requests(provider='boj_release', not_found_is_no_publication=True, max_attempts=1)
        days = list(dict.fromkeys(final_release_candidates(api_days[-1], today) + recent_api_days(api_days)))
        final_vals = fetch_final_releases(days, _rel.get)
    extra = [(d, v) for d, v in sorted(final_vals.items()) if d > api_days[-1]]
    if extra:
        print(f"Complemento BoJ «Final results»: {', '.join(d for d, _ in extra)} (API hasta {api_days[-1]})")
        for d, _ in extra:
            sources[d] = SOURCE_FINAL
        rows = rows + extra
    checked, bad = control_sources([(d, v) for d, v in rows if sources.get(d) == SOURCE_API], final_vals,
                                   prev_series, prev_sources)
    if checked:
        print(f"Control de fuentes TONA (tolerancia 0): {len(checked)} día(s) comprobado(s), {len(bad)} discrepancia(s)")
    if bad:
        msg = "TONA: discrepancia boj_api vs boj_final_results (tolerancia 0): " + "; ".join(
            "%s api=%.4f final=%.4f" % x for x in bad)
        print("AVISO " + msg)
        print("::warning title=TONA discrepancia de fuentes::" + msg)
        _ctx.degraded(msg)

    output_path = OUTPUT_DIR / OUTPUT_FILENAME
    _rep = _ctx.publish(output_path.name, render_csv(rows), retain_from=date_from.strftime("%Y%m%d"))
    print(f"Publicación {output_path.name}: {_rep['status']} {_rep.get('detail', '')}")
    if _rep.get("status") in ("PUBLISH", "NOOP", "HELD"):
        try:
            prov_dir.mkdir(parents=True, exist_ok=True)
            published = read_series(series_path)
            keep = [(d, v) for d, v in rows if d in published]
            new_src = render_sources(keep, sources)
            if (not src_path.exists()) or src_path.read_bytes().replace(b"\r\n", b"\n") != new_src:
                tmp = src_path.with_suffix(".csv.tmp")
                tmp.write_bytes(new_src)
                tmp.replace(src_path)
            print(f"Fuente por día: {SOURCE_REL_DIR}/{SOURCE_FILENAME}")
        except OSError as exc:
            print(f"AVISO fuente por día no escrita: {type(exc).__name__}")
    print(f"Descarga: {len(rows)} filas para {OUTPUT_FILENAME}")
    print(f"    Latest:   {rows[-1][0]} = {rows[-1][1]:.4f}%")
    print(f"    Earliest: {rows[0][0]} = {rows[0][1]:.4f}%")

    return _ctx.finish(0)


if __name__ == "__main__":
    sys.exit(main())
