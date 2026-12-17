"""
fetch_bis_ocr.py
================
Scraper for NZD Official Cash Rate (OCR) from BIS SDMX RESTful API.

Source:   BIS Data Portal — Central Bank Policy Rates (CBPOL)
Endpoint: https://stats.bis.org/api/v1/data/WS_CBPOL/D.NZ/all?format=csv
Dataflow: WS_CBPOL (Central Bank Policy Rates)
Key:      D.NZ (Daily frequency, New Zealand)
Format:   CSV with full SDMX metadata columns + observations
          Verified empirically (2026-05-27): returns data from 1985-01-04 onwards
Origin:   BIS retrieves OCR directly from Reserve Bank of New Zealand.
          BIS is the institutional intermediary; data is RBNZ-sourced.

Output:
    data/NZD_OCR.csv  — NZD Official Cash Rate in OHLCV format

License: BIS Terms of permitted use of BIS statistics (data.bis.org/help/legal).
         BIS statistics may be used for analytical/research purposes with attribution.

Notes:
    - This scraper replaces the previous fetch_ocr.py which attempted to scrape
      the RBNZ website directly (blocked by Cloudflare). BIS provides the same
      data through a clean REST API without anti-bot protection.
    - The series has a documented break on 17 Mar 1999 (overnight cash rate ->
      official cash rate). For 5-year backfill this break is not relevant.
    - Missing values are represented as "NaN" with OBS_STATUS="M" in the source.
      We filter these out.
    - The series is intended for the v3.0 dashboard as visual reference of NZD
      policy rate. The basis engine for NZD is postponed to v3.1 pending a
      reliable source for the 90-day bank bill (BKBM).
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
from g8common import policy_decisions as _pd  # noqa: E402  (Acta P-1)
from g8common import bis_bulk as _bulk  # noqa: E402  (respaldo oficial WS_CBPOL bulk zip)
from g8common import cb_direct as _cbd  # noqa: E402  (t655u: RBNZ B2 INM.DP1.N por delante del BIS)
from g8common import notify as _notify  # noqa: E402
from g8common import schedule as _sc  # noqa: E402

requests = None   # lo asigna main(): sustituto de requests.get basado en g8http


# Constants
BIS_URL = "https://stats.bis.org/api/v1/data/WS_CBPOL/D.NZ/all"
OUTPUT_PATH = Path(__file__).resolve().parent.parent / "data" / "NZD_OCR.csv"
HISTORY_YEARS = 5
TIMEOUT_SECONDS = 60  # BIS responses can be larger than other scrapers
USER_AGENT = "xccy-g8/1.0 (https://github.com/sanderdayan1982/xccy-g8)"

# CSV column indices (verified empirically against API response 2026-05-27)
# Header: FREQ,REF_AREA,UNIT_MEASURE,UNIT_MULT,TIME_FORMAT,COMPILATION,DECIMALS,
#         SOURCE_REF,SUPP_INFO_BREAKS,TITLE,TIME_PERIOD,OBS_VALUE,OBS_STATUS,
#         OBS_CONF,OBS_PRE_BREAK
TIME_PERIOD_COL = "TIME_PERIOD"
OBS_VALUE_COL = "OBS_VALUE"
OBS_STATUS_COL = "OBS_STATUS"


def fetch_bis_ocr_data(date_from: datetime, date_to: datetime) -> list[tuple[str, float]]:
    """
    Fetch NZD OCR daily data from BIS SDMX REST API v1.

    Returns list of (date_str_YYYYMMDD, rate_value) tuples sorted ascending.
    Missing observations (OBS_STATUS=M, value=NaN) are filtered out.
    """
    # t375u: mismo arreglo que fetch_bis_policy (t374u). Sin startPeriod la API v1 de WS_CBPOL
    # puede responder 200 con 0 bytes; con la fecha inicial de la ventana que ya usa el script
    # devuelve la serie. La ventana y el filtro de fechas no cambian.
    params = {"format": "csv", "startPeriod": date_from.strftime("%Y-%m-%d")}
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/csv",
    }

    response = requests.get(
        BIS_URL,
        params=params,
        headers=headers,
        timeout=TIMEOUT_SECONDS,
    )
    response.raise_for_status()

    text = response.text
    if not text or "TIME_PERIOD" not in text:
        raise ValueError(
            "BIS response empty or missing CSV header. "
            "API may have changed."
        )

    reader = csv.DictReader(text.splitlines())
    if not reader.fieldnames:
        raise ValueError("BIS CSV: no header row detected")

    if TIME_PERIOD_COL not in reader.fieldnames or OBS_VALUE_COL not in reader.fieldnames:
        raise ValueError(
            f"BIS CSV: expected columns {TIME_PERIOD_COL!r} and {OBS_VALUE_COL!r} "
            f"not found. Got: {reader.fieldnames}"
        )

    rows: list[tuple[str, float]] = []
    for row_dict in reader:
        time_period = (row_dict.get(TIME_PERIOD_COL) or "").strip()
        obs_value = (row_dict.get(OBS_VALUE_COL) or "").strip()
        obs_status = (row_dict.get(OBS_STATUS_COL) or "").strip().upper()

        if not time_period or not obs_value:
            continue

        # Filter missing observations (weekends, holidays)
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


def merge_rbnz(root, rows, today, cals, check_rows=True):
    """t655u: RBNZ (data/NZD_OCR_RBNZ.csv, publicado por el VPS) > BIS. Controles t628u; si fallan, aviso
    explícito y se sigue con el BIS (y luego policy_decisions como último recurso). → (rows, estado)."""
    path = os.path.join(root, "data", _cbd.NZ_RBNZ_FILE)
    if not os.path.exists(path):
        print("AVISO: RBNZ %s aún no publicado: sigue BIS + decisiones" % _cbd.NZ_RBNZ_FILE, file=sys.stderr)
        return rows, "absent"
    try:
        rb, state, warns = _cbd.read_rbnz_ocr(open(path, encoding="utf-8").read(), today, cals,
                                             bis_rows=rows if check_rows else None)
    except _cbd.DirectError as exc:
        print("AVISO: %s → no se usa el RBNZ; sigue BIS + decisiones" % exc, file=sys.stderr)
        return rows, "rejected"
    for w in warns:
        print("AVISO: " + w, file=sys.stderr)
    merged, ahead, fixed, mw = _cbd.merge(rows or [], rb, "NZ")
    for w in mw:
        print("AVISO: " + w, file=sys.stderr)
    print("RBNZ B2 INM.DP1.N (%s): %d obs, último %s; +%d por delante del BIS, %d corregidas"
          % (state, len(rb), rb[-1][0], ahead, fixed))
    return merged, state


def alert_unreflected(root, official_rows, decisions, today, cals, now_ts=None):
    """t655u: Telegram si una decisión verificada ya efectiva no aparece en la serie oficial (RBNZ/BIS) tras
    1 día hábil NZ. Una vez por clave y día (AlertBook con daily_guard). → lista de avisos."""
    import time
    # t657u: también la evidencia verificada (policy_evidence.json: comunicado RBNZ + calendario), no solo
    # policy_decisions.csv, para que el aviso salte aunque nadie haya llenado policy_decisions.csv.
    verified = _cbd.all_verified_decisions(root, decisions, "NZD_OCR.csv", "NZ")
    late = _cbd.unreflected_decisions(official_rows, verified, "NZ", today, cals)
    alerts = {"NZ_OCR_UNREFLECTED:%s" % eff: (
        "NZD_OCR: decisión verificada %s %.2f%% ya efectiva y la serie oficial (RBNZ/BIS) no la refleja "
        "tras 1 día hábil NZ (plazo %s). Se publica con policy_decisions como último recurso." % (eff, rate, dl))
        for eff, rate, dl in late}
    book = _notify.AlertBook(os.path.join(root, "data", "_ingest", "nzd_ocr_reflect_alert_state.json"), daily_guard=True)
    now_ts = time.time() if now_ts is None else now_ts
    plan = book.plan(alerts, now_ts)
    sent, pending = set(), []
    for kind, key, text in plan:
        msg = "<b>G8 · NZD OCR</b>\n" + kind + ": " + text
        res = _notify.send(msg)
        if res == "SENT":
            sent.add(key)
        elif res != "DRY":
            pending.append(msg)
    if os.environ.get("G8_NO_SEND") != "1":
        book.commit(alerts, sent, now_ts, pending)
    for t in alerts.values():
        print("AVISO: " + t, file=sys.stderr)
    return list(alerts.values())


def main() -> int:
    global requests
    _ctx = _ingest.Ingest('fetch_bis_ocr')
    requests = _ctx.requests(provider='bis')
    today = datetime.utcnow()
    date_from = today - timedelta(days=365 * HISTORY_YEARS)

    print(f"Fetching NZD OCR from {date_from.date()} to {today.date()}")
    print(f"BIS Dataflow: WS_CBPOL / D.NZ (Daily, New Zealand)")

    try:
        decisions = _pd.load(_ctx.root)
    except _pd.DecisionError as exc:
        print(f"ERROR: policy_decisions.csv inválido: {exc}", file=sys.stderr)
        decisions = []

    bis_rc = 0
    try:
        rows = fetch_bis_ocr_data(date_from, today)
        if not rows:
            raise ValueError("No NZD OCR rows returned from BIS")
    except requests.HTTPError as exc:
        print(f"ERROR: BIS HTTP error for NZ: {exc}", file=sys.stderr)
        rows, bis_rc = None, 1
    except requests.RequestException as exc:
        print(f"ERROR: BIS network error for NZ: {exc}", file=sys.stderr)
        rows, bis_rc = None, 1
    except Exception as exc:
        print(f"ERROR: NZD OCR fetch failed: {exc}", file=sys.stderr)
        rows, bis_rc = None, 1

    published = _pd.read_published(os.path.join(_ctx.root, 'data', OUTPUT_PATH.name))
    # t375u: mismo criterio que fetch_bis_policy (t374u). El CSV publicado mezcla filas del BIS con
    # decisiones verificadas (Acta P-1), que van por delante del BIS. Que lo publicado sea más reciente
    # que la API no prueba que la API vaya atrasada: solo se consulta el bulk oficial y el respaldo se
    # activa (DEGRADED) si el propio BIS (bulk) va por delante de la API. Filas no BIS más recientes no degradan.
    if rows is None or (published and rows[-1][0] < published[-1][0]):
        try:
            response = _ctx.requests(provider='bis', max_attempts=1).get(_bulk.URL, timeout=60)
            backup = _bulk.parse(response.content, 'NZ', date_from.date().isoformat(), today.date().isoformat())
            if rows is not None and backup[-1][0] <= rows[-1][0]:
                print('BIS bulk: último %s, la API está al día (último %s); las filas posteriores de lo publicado '
                      'no son del BIS (decisiones verificadas): sin respaldo'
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

    cals = _sc.load_calendars(_ctx.root)
    if rows is None:
        # t655u: RBNZ también con el BIS caído (sobre el último CSV publicado).
        base = _pd.read_published(os.path.join(_ctx.root, "data", OUTPUT_PATH.name))
        # El CSV publicado ya lleva filas de policy_decisions: no sirve de referencia de regresión del RBNZ.
        merged, rb_state = merge_rbnz(_ctx.root, base, today.date(), cals, check_rows=False)
        if rb_state in ("fresh", "stale") and merged != base:
            rows = merged
    else:
        rows, rb_state = merge_rbnz(_ctx.root, rows, today.date(), cals)
        try:
            alert_unreflected(_ctx.root, rows, decisions, today.date(), cals)
        except Exception as exc:  # noqa: BLE001 — el aviso nunca tumba la descarga
            print(f"AVISO: alerta de decisión no reflejada no evaluada: {exc}", file=sys.stderr)

    if rows is None:
        # Acta P-1: BIS caído → último CSV publicado + decisiones verificadas. El fallo sigue en rc=1.
        rows = _pd.read_published(os.path.join(_ctx.root, "data", OUTPUT_PATH.name))
        rows, added, warns = _pd.apply(rows, "NZ", decisions, today.date())
        for w in warns:
            print(f"AVISO: {w}", file=sys.stderr)
        if added:
            _rep = _ctx.publish(OUTPUT_PATH.name, render_csv(rows), retain_from=date_from.strftime("%Y%m%d"))
            print(f"Publicación {OUTPUT_PATH.name} (BIS caído, decisión verificada): {_rep['status']} +{added} filas")
        return _ctx.finish(bis_rc)

    rows, added, warns = _pd.apply(rows, "NZ", decisions, today.date())
    for w in warns:
        print(f"AVISO: {w}", file=sys.stderr)
    if added:
        print(f"Decisión verificada por delante del BIS: +{added} filas hasta {rows[-1][0]} = {rows[-1][1]:.4f}%")

    _rep = _ctx.publish(OUTPUT_PATH.name, render_csv(rows), retain_from=date_from.strftime("%Y%m%d"))

    print(f"Publicación {OUTPUT_PATH.name}: {_rep['status']} {_rep.get('detail', '')}")
    print(f"Descarga: {len(rows)} filas para {OUTPUT_PATH.name}")
    print(f"     Latest: {rows[-1][0]} = {rows[-1][1]:.4f}%")
    print(f"     Earliest: {rows[0][0]} = {rows[0][1]:.4f}%")
    return _ctx.finish(0)


if __name__ == "__main__":
    sys.exit(main())
