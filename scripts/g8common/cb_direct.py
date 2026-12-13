"""
g8common/cb_direct.py — Acta P-4 (2026-10-01)
==============================================
Tipo oficial leído DIRECTAMENTE del banco central, por delante del BIS (WS_CBPOL publica con días o
semanas de retraso), solo donde GitHub Actions llega:

  AU  RBA tabla F1 (diaria) · Series ID FIRMMCRTD «Cash Rate Target»
      https://www.rba.gov.au/statistics/tables/csv/f1-data.csv   (misma tabla que fetch_aonia.py)
  GB  BoE IADB · IUDBEDR «Official Bank Rate» (diaria)
      https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp (mismo endpoint que fetch_sonia.py)

Verificado en la fuente el 1-oct-2026: F1 FIRMMCRTD 4.60 desde el 30-sep (BIS: 4.35 hasta el 24-sep);
IUDBEDR 3.75 hasta el 30-sep (BIS hasta el 28-sep).
No llegan desde Actions (403): SNB (data.snb.ch), BoJ, RBNZ → siguen BIS + decisiones verificadas (Acta P-1).

  NZ  t655u (OWNER 13-dic-2026): RBNZ B2 INM.DP1.N «Official Cash Rate (OCR)», del mismo libro B2 que ya
      descarga el job nzd-b2 del VPS (sin descargas nuevas); el VPS lo publica como data/NZD_OCR_RBNZ.csv.
      Se lee del repo con los controles t628u (columnas, frescura por calendario NZ, regresión de fuente).
      Prioridad: RBNZ > BIS > policy_decisions.csv (último recurso). Comparación del 12-dic-2026 en
      1233 fechas comunes (20211213–20261203): 0 diferencias.

Doctrina
  · El banco central es la fuente primaria: en una fecha que publican ambos, manda el banco central y la
    discrepancia con el BIS se avisa. Por delante del BIS, el banco central prolonga la serie.
  · Fuente directa caída o con formato cambiado → aviso explícito y se sigue con BIS + decisiones (nunca se inventa).
"""

import csv
import io
from datetime import datetime, timedelta

RBA_F1_URL = "https://www.rba.gov.au/statistics/tables/csv/f1-data.csv"
RBA_SERIES = "FIRMMCRTD"
BOE_IADB_URL = "https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp"
BOE_SERIES = "IUDBEDR"
USER_AGENT = "g8-macro-pipeline/1.0 (https://github.com/sanderdayan1982/g8-macro-pipeline)"

SOURCES = {
    "AU": "RBA F1 FIRMMCRTD (Cash Rate Target, daily)",
    "GB": "BoE IADB IUDBEDR (Official Bank Rate, daily)",
    "NZ": "RBNZ B2 INM.DP1.N (OCR, daily; data/NZD_OCR_RBNZ.csv publicado por el job nzd-b2 del VPS)",
}
NZ_RBNZ_FILE = "NZD_OCR_RBNZ.csv"
NZ_CALENDAR = "NZ"
NZ_LAG_BD = 1      # «Data is released daily with a one business day lag» (página B2 del RBNZ)
NZ_GRACE_BD = 1
HOLE_WINDOW_DAYS = 60


class DirectError(ValueError):
    pass


def parse_rba_f1(text, series=RBA_SERIES):
    """RBA F1 CSV → list[(yyyymmdd, float)] para el Series ID dado. Celdas vacías se omiten."""
    rows = list(csv.reader(io.StringIO(text)))
    sid = next((r for r in rows[:30] if r and r[0].strip() == "Series ID"), None)
    if sid is None:
        raise DirectError("RBA F1: falta la fila 'Series ID' (¿cambió el formato?)")
    try:
        col = [c.strip() for c in sid].index(series)
    except ValueError:
        raise DirectError("RBA F1: serie %s ausente (columnas: %s)" % (series, ",".join(sid[1:8])))
    out = []
    for r in rows:
        if len(r) <= col or not r[0].strip() or not r[col].strip():
            continue
        try:
            d = datetime.strptime(r[0].strip(), "%d-%b-%Y")
            out.append((d.strftime("%Y%m%d"), float(r[col])))
        except ValueError:
            continue
    if not out:
        raise DirectError("RBA F1: %s sin observaciones" % series)
    return sorted(out)


def parse_boe_iadb(text, series=BOE_SERIES):
    """BoE IADB CSV (DATE,<code>; '30 Sep 2026') → list[(yyyymmdd, float)]."""
    rdr = csv.reader(io.StringIO(text))
    head = next(rdr, None)
    if not head or head[0].strip().upper() != "DATE" or series not in [h.strip() for h in head]:
        raise DirectError("BoE IADB: cabecera inesperada %r (¿cambió el formato?)" % (head,))
    col = [h.strip() for h in head].index(series)
    out = []
    for r in rdr:
        if len(r) <= col:
            continue
        try:
            d = datetime.strptime(r[0].strip(), "%d %b %Y")
            out.append((d.strftime("%Y%m%d"), float(r[col])))
        except ValueError:
            continue
    if not out:
        raise DirectError("BoE IADB: %s sin observaciones" % series)
    return sorted(out)


def fetch(country, get, date_from, date_to):
    """→ list[(yyyymmdd, float)] dentro de [date_from, date_to]. get = sustituto de requests.get (g8http).
    Lanza DirectError (formato) o la excepción HTTP del transporte."""
    headers = {"User-Agent": USER_AGENT, "Accept": "text/csv"}
    if country == "AU":
        r = get(RBA_F1_URL, headers=headers, timeout=60)
        r.raise_for_status()
        rows = parse_rba_f1(r.text)
    elif country == "GB":
        params = {"csv.x": "yes", "Datefrom": date_from.strftime("%d/%b/%Y"), "Dateto": "now",
                  "SeriesCodes": BOE_SERIES, "CSVF": "TN", "UsingCodes": "Y", "VPD": "Y", "VFD": "N"}
        r = get(BOE_IADB_URL, params=params, headers=headers, timeout=60)
        r.raise_for_status()
        rows = parse_boe_iadb(r.text)
    else:
        return []
    lo, hi = date_from.strftime("%Y%m%d"), date_to.strftime("%Y%m%d")
    return [x for x in rows if lo <= x[0] <= hi]


def merge(bis_rows, direct_rows, country):
    """BIS + banco central. Mismo día: manda el banco central (aviso si difieren). Por delante: banco central.
    → (rows, añadidas_por_delante, corregidas, avisos)."""
    warnings = []
    by = dict(bis_rows or [])
    last_bis = max(by) if by else ""
    fixed = 0
    for k, v in direct_rows:
        if k in by and abs(by[k] - v) > 1e-9:
            warnings.append("discrepancia %s %s: BIS %.4f vs banco central %.4f (manda el banco central)"
                            % (country, k, by[k], v))
            fixed += 1
        by[k] = v
    ahead = sum(1 for k, _ in direct_rows if k > last_bis)
    return sorted(by.items()), ahead, fixed, warnings



def parse_rbnz_ocr(text):
    """data/NZD_OCR_RBNZ.csv (Date,Value; AAAA-MM-DD) → list[(yyyymmdd, float)]. Control t628u de columnas."""
    rdr = csv.reader(io.StringIO(text or ""))
    head = next(rdr, None)
    if [h.strip() for h in (head or [])] != ["Date", "Value"]:
        raise DirectError("RBNZ %s: columnas inesperadas %r (se esperaba Date,Value)" % (NZ_RBNZ_FILE, head))
    out = []
    for r in rdr:
        if not r or not r[0].strip():
            continue
        if len(r) < 2:
            raise DirectError("RBNZ %s: fila incompleta %r" % (NZ_RBNZ_FILE, r))
        try:
            d = datetime.strptime(r[0].strip(), "%Y-%m-%d")
            out.append((d.strftime("%Y%m%d"), float(r[1])))
        except ValueError:
            raise DirectError("RBNZ %s: fila ilegible %r" % (NZ_RBNZ_FILE, r))
    if not out:
        raise DirectError("RBNZ %s: sin observaciones" % NZ_RBNZ_FILE)
    return sorted(out)


def _ymd(s):
    return datetime.strptime(s, "%Y%m%d").date()


def read_rbnz_ocr(text, today, cals, bis_rows=None, is_bd=None, add_bd=None):
    """Controles t628u sobre el fichero RBNZ ya publicado en el repo. → (rows, estado, avisos).

    estado: "fresh" | "stale" (se usa, con aviso: son observaciones oficiales, solo van tarde).
    Lanza DirectError si faltan columnas o la fuente retrocede frente al BIS (t611u): en ese caso no se usa
    y se sigue con BIS + decisiones, nunca en silencio."""
    if is_bd is None or add_bd is None:
        from g8common import schedule as _sc
        is_bd, add_bd = _sc.is_bd, _sc.add_bd
    rows = parse_rbnz_ocr(text)
    warns = []
    last = rows[-1][0]
    if bis_rows:
        last_bis_bd = max((k for k, _ in bis_rows if is_bd(cals, NZ_CALENDAR, _ymd(k))), default="")
        if last_bis_bd and last < last_bis_bd:
            raise DirectError("RBNZ %s retrocede: termina %s y el BIS ya tiene %s (regresión de fuente, t611u)"
                              % (NZ_RBNZ_FILE, last, last_bis_bd))
        have = {k for k, _ in rows}
        # Solo la ventana reciente: sources/calendars.csv cubre festivos NZ desde 2026 y en la historia el BIS
        # publica también festivos NZ (50 días en 2021-2026), que el RBNZ no imprime y no son huecos.
        lo = max(rows[0][0], (_ymd(last) - timedelta(days=HOLE_WINDOW_DAYS)).strftime("%Y%m%d"))
        holes = [k for k, _ in bis_rows if lo <= k <= last and k not in have
                 and is_bd(cals, NZ_CALENDAR, _ymd(k))]
        if holes:
            raise DirectError("RBNZ %s: faltan %d días hábiles NZ que el BIS sí tiene (p. ej. %s) — regresión de fuente"
                              % (NZ_RBNZ_FILE, len(holes), ", ".join(holes[:3])))
    expected = add_bd(cals, NZ_CALENDAR, today, -(NZ_LAG_BD + NZ_GRACE_BD))
    state = "fresh"
    if _ymd(last) < expected:
        state = "stale"
        warns.append("RBNZ %s va tarde: último %s, esperado ≥ %s (1 día hábil de desfase + 1 de gracia)"
                     % (NZ_RBNZ_FILE, last, expected.strftime("%Y%m%d")))
    return rows, state, warns


def unreflected_decisions(official_rows, decisions, country, today, cals, is_bd=None, add_bd=None, window_days=60):
    """t655u: decisiones verificadas ya efectivas que la serie oficial aún no refleja pasado 1 día hábil del país.
    official_rows = solo observaciones oficiales (RBNZ/BIS), nunca las filas añadidas por policy_decisions.
    → list[(effective_yyyymmdd, rate, plazo_yyyymmdd)]."""
    if is_bd is None or add_bd is None:
        from g8common import schedule as _sc
        is_bd, add_bd = _sc.is_bd, _sc.add_bd
    from datetime import timedelta
    out = []
    for d in decisions or []:
        if d.get("country") != country:
            continue
        eff = d.get("effective") or d.get("effective_date")
        eff = eff if hasattr(eff, "year") else datetime.strptime(str(eff), "%Y-%m-%d").date()
        if eff > today or (today - eff) > timedelta(days=window_days):
            continue
        deadline = add_bd(cals, NZ_CALENDAR if country == "NZ" else country, eff, 1)
        if today <= deadline:
            continue
        rate = float(d.get("rate"))
        k0 = eff.strftime("%Y%m%d")
        if not any(k >= k0 and abs(v - rate) < 1e-9 for k, v in (official_rows or [])):
            out.append((k0, rate, deadline.strftime("%Y%m%d")))
    return out


def evidence_decisions(root, output="NZD_OCR.csv", country="NZ"):
    """t657u (OWNER 13-dic-2026): decisiones verificadas de sources/policy_evidence.json (comunicado del banco central
    + calendario oficial), independientes de la serie oficial y de policy_decisions.csv. Una entrada por fichero:
    rate + effective_on_or_before. → list[dict(country, effective, rate, source)] (vacía si no hay evidencia)."""
    import json
    import os
    try:
        with open(os.path.join(root, "sources", "policy_evidence.json"), encoding="utf-8") as fh:
            ev = (json.load(fh).get("policies") or {}).get(output) or {}
        eff = datetime.strptime(str(ev.get("effective_on_or_before", "")), "%Y-%m-%d").date()
        rate = float(ev["rate"])
    except (OSError, ValueError, KeyError, TypeError):
        return []
    return [{"country": country, "effective": eff, "rate": rate,
             "source": "policy_evidence.json: %s" % (ev.get("source") or "")}]


def all_verified_decisions(root, decisions, output="NZD_OCR.csv", country="NZ"):
    """policy_decisions.csv + policy_evidence.json, sin duplicados (misma fecha efectiva y mismo tipo)."""
    out, seen = [], set()
    for d in list(decisions or []) + evidence_decisions(root, output, country):
        eff = d.get("effective") or d.get("effective_date")
        key = (d.get("country"), str(eff), round(float(d.get("rate")), 6))
        if key not in seen:
            seen.add(key)
            out.append(d)
    return out
