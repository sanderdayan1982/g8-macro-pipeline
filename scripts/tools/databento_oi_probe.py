#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""databento_oi_probe.py — consulta ÚNICA de solo lectura (t488u + t489u, Sander, 5-dic-2026).

Pregunta: ¿el open interest (statistics, stat_type 9) de la sesión 2026-12-03 de los 6 productos
afectados llegó a Databento, y cuándo? El colector de cme_options falla la cordura de EUU porque ese
OI sale en cero dentro de su ventana fija (fin = día hábil siguiente + 06:00 UTC).

Reglas (órdenes literales de Sander):
  1. metadata.get_cost de la consulta mínima (un solo get_cost con los 6 padres, schema statistics,
     misma DATASET y simbología parent que cme_options_collector.py).
  2. Si get_cost >= 5.00 USD (incluido exactamente 5.00) → rc 0 y «coste ≥ 5 USD: no se consulta».
     Nada más. Si < 5.00 USD → la consulta mínima, solo lectura.
  3. Solo lectura: no escribe ficheros, no hace commits, no sube artefactos. Las respuestas viven en
     memoria y se descartan.
  4. Salida SOLO: por producto «OI 3-dic: cero / no cero» y la hora de llegada (ts_recv) si se ve.
     Ninguna cifra de mercado (OI, precios, settles, recuentos) ni en el log ni en ningún sitio.
     El coste exacto de get_cost SÍ sale (no es dato con licencia).
La clave (DATABENTO_API_KEY) solo se lee del entorno del proceso y va como autenticación HTTP; no se
imprime, no se escribe y los errores solo muestran la clase de la excepción o el código HTTP.

«t489u · orden expresa de Sander 5-dic-2026: consulta única a Databento con tope < 5 USD.»
"""
import csv
import io
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")
import cme_options_collector as C  # noqa: E402  (solo constantes y parse_db_ts; no se ejecuta nada)

TAG = "DB-OI-PROBE"
DATASET = C.DATASET
STAT_OI = C.STAT_OI
BASE = C.BASE
PRODUCTS = ["EUU.OPT", "JPU.OPT", "GBU.OPT", "6E.FUT", "6J.FUT", "6S.FUT"]
SESSION = "2026-12-03"
WINDOW_END = "2026-12-05T12:00:00"          # ventana ampliada pedida por Sander (UTC)
COLLECTOR_CUTOFF = "2026-12-04T06:00:00"    # fin de ventana del colector para esta sesión (UTC)
COST_CAP = Decimal("5.00")
WAT = timezone(timedelta(hours=1))
RETRIES = 3
BACKOFF_S = [10, 30, 60]

STOP_MESSAGE = "coste ≥ 5 USD: no se consulta"

# Lo único numérico que puede salir en una línea: etiquetas de orden, productos, fechas, horas y el coste.
_ALLOWED = [
    r"t48[89]u", r"(?<![A-Za-z0-9])(?:EUU|JPU|GBU|6E|6J|6S)\.(?:OPT|FUT)(?![A-Za-z0-9])",
    r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)", r"(?<!\d)\d{2}:\d{2}(?!\d)Z?",
    r"(?<![\d.])\d+(?:\.\d+)? USD(?![A-Za-z])", r"(?<![\d.])3-dic\b",
]


class ProbeError(Exception):
    """Fallo ruidoso sin detalles sensibles."""


def safe_line(text):
    """Falla si la línea lleva algún dígito fuera de la lista permitida (cifra de mercado)."""
    rest = text
    for pattern in _ALLOWED:
        rest = re.sub(pattern, "", rest)
    if re.search(r"\d", rest):
        raise ProbeError("salida con cifra no permitida; se corta")
    return text


def emit(text, out):
    out.write(safe_line(text) + "\n")


def make_api(key, sleep=time.sleep):
    """Devuelve api(endpoint, params) -> (status, texto). La clave solo va como auth HTTP."""
    import requests

    auth = (key, "")

    def api(endpoint, params):
        last = "?"
        for attempt in range(RETRIES):
            try:
                r = requests.get("%s/%s" % (BASE, endpoint), params=params, auth=auth, timeout=300)
            except requests.RequestException as exc:   # solo la clase, nunca el mensaje
                last = type(exc).__name__
                sleep(BACKOFF_S[min(attempt, len(BACKOFF_S) - 1)])
                continue
            if r.status_code in (200, 206):
                return r.status_code, r.text
            if 500 <= r.status_code < 600:
                last = "HTTP %d" % r.status_code
                sleep(BACKOFF_S[min(attempt, len(BACKOFF_S) - 1)])
                continue
            return r.status_code, ""
        raise ProbeError("fuente no disponible (%s)" % re.sub(r"\d{3}", "5xx", last))

    return api


def _fmt_utc(dt):
    return dt.strftime("%Y-%m-%d %H:%MZ")


def _fmt_wat(dt):
    return dt.astimezone(WAT).strftime("%H:%M")


def analyse_oi(csv_text, session):
    """(hay_oi, primera_recv, ultima_recv). «hay_oi» = alguna fila OI de ese ts_ref con cantidad > 0.

    Se ignoran los spreads (símbolo con «-» o «:»). Las cantidades se leen para decidir cero / no cero
    y se descartan: nunca se imprimen ni se guardan.
    """
    reader = csv.DictReader(io.StringIO(csv_text))
    need = {"stat_type", "ts_ref", "ts_recv", "quantity", "symbol"}
    if not reader.fieldnames or not need.issubset(set(reader.fieldnames)):
        raise ProbeError("esquema de statistics distinto del esperado")
    first = last = None
    found = False
    for row in reader:
        if str(row.get("stat_type")).strip() != STAT_OI:
            continue
        if str(row.get("ts_ref", ""))[:10] != session:
            continue
        symbol = row.get("symbol") or ""
        if "-" in symbol or ":" in symbol:
            continue
        try:
            qty = Decimal(str(row.get("quantity", "")).strip())
        except InvalidOperation:
            continue
        if qty <= 0:
            continue
        found = True
        try:
            recv = C.parse_db_ts(row["ts_recv"])
        except Exception:
            continue
        if first is None or recv < first:
            first = recv
        if last is None or recv > last:
            last = recv
    return found, first, last


def run(api, out=None, session=SESSION, window_end=WINDOW_END, products=None):
    """Ejecuta la consulta única. Devuelve el rc (0 también al parar por coste)."""
    out = out or sys.stdout
    products = list(products or PRODUCTS)
    emit("[%s] t488u/t489u · consulta única · sesión %s · ventana hasta %sZ" % (TAG, session, window_end[:16]), out)

    status, text = api("metadata.get_dataset_range", {"dataset": DATASET})
    if status != 200:
        raise ProbeError("get_dataset_range falló (HTTP %s)" % ("4xx" if status < 500 else "5xx"))
    import json
    info = json.loads(text)
    avail = C.parse_db_ts(info.get("end") or info.get("available_end", ""))
    want = C.parse_db_ts(window_end)
    end_dt = min(want, avail - timedelta(minutes=1))
    end = end_dt.strftime("%Y-%m-%dT%H:%M:%S")
    if end_dt < want:
        emit("[%s] ventana recortada al fin disponible: %sZ" % (TAG, end[:16]), out)

    status, text = api("metadata.get_cost", {
        "dataset": DATASET, "schema": "statistics", "symbols": ",".join(products),
        "stype_in": "parent", "start": session, "end": end,
    })
    if status != 200:
        raise ProbeError("get_cost falló (HTTP %s)" % ("4xx" if status < 500 else "5xx"))
    try:
        cost = Decimal(text.strip())
    except InvalidOperation:
        raise ProbeError("get_cost devolvió un valor no numérico")
    emit("[%s] get_cost = %s USD (tope < 5.00 USD)" % (TAG, format(cost, "f")), out)
    if cost >= COST_CAP:
        emit("[%s] %s" % (TAG, STOP_MESSAGE), out)
        return 0

    cutoff = C.parse_db_ts(COLLECTOR_CUTOFF)
    for parent in products:
        status, body = api("timeseries.get_range", {
            "dataset": DATASET, "schema": "statistics", "symbols": parent, "stype_in": "parent",
            "start": session, "end": end, "encoding": "csv", "pretty_px": "true",
            "pretty_ts": "true", "map_symbols": "true",
        })
        if status != 200 and status != 206:
            raise ProbeError("%s: get_range falló (HTTP %s)" % (parent, "4xx" if status < 500 else "5xx"))
        found, first, last = analyse_oi(body, session)
        body = None
        if not found:
            emit("[%s] %s · OI 3-dic: cero" % (TAG, parent), out)
            continue
        if first is None:
            emit("[%s] %s · OI 3-dic: no cero · llegada ts_recv: no visible" % (TAG, parent), out)
            continue
        outside = "sí" if last > cutoff else "no"
        emit("[%s] %s · OI 3-dic: no cero · llegada ts_recv %s–%s (%s–%s WAT) · después de las 06:00Z del colector: %s"
             % (TAG, parent, _fmt_utc(first), _fmt_utc(last)[11:], _fmt_wat(first), _fmt_wat(last), outside), out)
    return 0


def main():
    key = os.environ.get("DATABENTO_API_KEY", "").strip()
    if not key:
        print("[%s] FAIL: falta DATABENTO_API_KEY en el entorno" % TAG, file=sys.stderr)
        return 1
    try:
        return run(make_api(key))
    except ProbeError as exc:
        print("[%s] FAIL: %s" % (TAG, exc), file=sys.stderr)
        return 1
    except Exception as exc:   # noqa: BLE001 — solo la clase, nunca el mensaje
        print("[%s] FAIL: %s" % (TAG, type(exc).__name__), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
