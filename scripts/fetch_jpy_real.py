#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
fetch_jpy_real.py
=================
JPY REAL 10Y + BEI diario, real de MERCADO, desde los JGBi del JSDA.

QUÉ HACE
--------
El JSDA (Japan Securities Dealers Association) publica cada día hábil las
"Reference Statistical Prices [Yields] for OTC Bond Transactions" (CSV), que
incluyen los JGBi (10-year Inflation-Indexed Bonds) como PRECIO limpio per-100-face.
De ahí:

  * REAL10 = YTM real del JGBi ON-THE-RUN (el más nuevo, ~10y) calculado del
            precio + su cupón fijo (tabla del MoF) + vencimiento.
  * NOM10  = nominal 10Y interpolado de los JGB con cupón (code 02, compound yield).
  * BE10   = NOM10 - REAL10  (Breakeven Inflation 10Y).

MÉTODO
------
Replica el cálculo OFICIAL del BEI del MoF (Ministry of Finance): compound yield
del JGBi NUEVO vs el 10-Year nominal. Usar solo el on-the-run evita los JGBi viejos
ilíquidos (quotes con el mínimo de reporting members → ruido/kinks). La indexación
NO entra: el yield se computa del precio per-100-face + cupón + vencimiento (el MoF
lo confirma), y los bonos líquidos recientes encajan suaves sin ajustarla.

Salida: data/RY_G8_JPY.csv  (DATE,NOM10,REAL10,BE10 ; DATE=YYYYMMDD ; valores en %)

URL (sin descubrimiento, construible desde la fecha)
----------------------------------------------------
  https://market.jsda.or.jp/en/statistics/bonds/prices/otc/files/{YYYY}/ES{YYMMDD}.csv
  ('ES' = precios/yields ; 'ER' = rating matrix, NO). Publicado 10:00 JST días hábiles;
  la fecha del fichero es la fecha de publicación (quotes de las 15:00 del día hábil previo).

CUPONES (tabla estática del MoF — Auction_Results_for_JGBs.xls, hoja 10年物価連動)
------------------------------------------------------------------------------
  Cuando se emita un JGBi nuevo (~anual, la subasta de mayo), añade una línea a COUPONS.
  Si el on-the-run no tiene cupón conocido, el scraper AVISA ruidoso y usa el más nuevo
  con cupón conocido (sigue produciendo, pero te alerta a añadir el nuevo).

FRESHNESS GATE
--------------
Sale !=0 (CI rojo) si el fichero más reciente que encuentra es más viejo que
STALENESS_LIMIT_DAYS. Mata la clase de fallo "stale silencioso".

USO
---
  python3 fetch_jpy_real.py                 # producción: baja el CSV del día, escribe
  python3 fetch_jpy_real.py --test FILE.csv # valida el parseo/cálculo contra un CSV local
  python3 fetch_jpy_real.py --dry-run       # baja+calcula, imprime, NO escribe
"""

import sys
import os
import re
import ssl
import csv
import io
import argparse
import datetime as dt
import urllib.request
import urllib.error
import socket

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from g8common import ingest as _ingest  # noqa: E402  (lote 3B: HTTP común + publicación segura)

# Forzar IPv4: en redes con IPv6 roto (p.ej. Starlink->Japón) urllib se cuelga probando
# IPv6 primero. Esto resuelve solo IPv4, como hace el navegador en la práctica. Inofensivo
# en GitHub Actions (runners IPv4-only). Desactivable con FORCE_IPV4=0.
if os.environ.get("FORCE_IPV4", "1") != "0":
    _orig_gai = socket.getaddrinfo
    def _gai_ipv4(host, port, family=0, type=0, proto=0, flags=0):
        return _orig_gai(host, port, socket.AF_INET, type, proto, flags)
    socket.getaddrinfo = _gai_ipv4

# --------------------------------------------------------------------------- #
# CONFIG
# --------------------------------------------------------------------------- #
JSDA_BASE = os.environ.get(
    "JSDA_BASE", "https://market.jsda.or.jp/en/statistics/bonds/prices/otc/files")
OUT_CSV = os.path.join("data", "RY_G8_JPY.csv")
TARGET_TENOR_Y = 10.0
STALENESS_LIMIT_DAYS = 7
LOOKBACK_DAYS = 9               # días hacia atrás a probar para hallar el último CSV
FILL_MAX_BACK_DAYS = 45         # t467u: tope (días naturales hacia atrás desde el último fichero) del relleno de huecos
ENCODING = "shift_jis"
OTR_MIN_RESID = 8.5            # el on-the-run 10Y debe rondar ~9-10y; aviso si baja de esto

QUALITY_TAG = "PROXY_OTR_JGBI"
SOURCE_NOTE = "On-the-run 10Y JGBi real (JSDA price + MoF coupon; MoF BEI method)"

# Cupones fijos por serie JGBi (%), de Auction_Results_for_JGBs.xls (hoja 10年物価連動).
# Tabla COMPLETA #1-#31. Al emitirse un JGBi nuevo (~anual), añade una línea aquí.
COUPONS = {
    1: 1.200, 2: 1.100, 3: 0.500, 4: 0.500, 5: 0.800, 6: 0.800, 7: 0.800,
    8: 1.000, 9: 1.100, 10: 1.100, 11: 1.200, 12: 1.200, 13: 1.300, 14: 1.200,
    15: 1.400, 16: 1.400, 17: 0.100, 18: 0.100, 19: 0.100, 20: 0.100, 21: 0.100,
    22: 0.100, 23: 0.100, 24: 0.100, 25: 0.200, 26: 0.005, 27: 0.005,
    28: 0.005, 29: 0.005, 30: 0.005, 31: 0.600,
}

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
JGBI_NAME_RE = re.compile(r"I/L\s*(\d+)", re.I)


# --------------------------------------------------------------------------- #
# HTTP — lote 3B: g8http a través del contexto de ingestión (reintentos 1+3 con presupuesto, Retry-After,
# TLS verificado; sin verificación solo con G8_ALLOW_INSECURE_TLS=1 en ejecución manual). Un 404 en el
# fichero de un día es «sin publicación» (no se reintenta ni cuenta como fallo).
# --------------------------------------------------------------------------- #
_ctx = None


def _context():
    global _ctx
    if _ctx is None:
        _ctx = _ingest.Ingest("fetch_jpy_real")
    return _ctx


class _Resp(object):
    def __init__(self, data):
        self._data, self.status = data, 200

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _open(url, timeout=60):
    """Compatibilidad con backfill_jpy_real.py (ejecución manual larga): g8http con presupuesto propio de 6 h
    (reintentos, Retry-After persistido, TLS verificado). Un 404 se entrega como urllib.error.HTTPError, que es
    lo que el backfill interpreta como «día sin fichero»."""
    from g8common import legacy as _legacy
    try:
        data = _legacy.http_get_bytes(url, timeout=timeout, headers={"User-Agent": UA, "Accept": "*/*"},
                                      budget_obj=_legacy.budget("backfill_jpy_real", 6 * 3600), log=None)
    except _legacy.LegacyHTTPError as e:
        raise urllib.error.HTTPError(url, e.result.status or 599, "%s: %s" % (e.cls, e.result.detail), {}, None)
    return _Resp(data)


def _url_for(d):
    return "%s/%04d/ES%02d%02d%02d.csv" % (JSDA_BASE, d.year, d.year % 100, d.month, d.day)


def fetch_latest_csv():
    """Prueba desde hoy hacia atrás hasta hallar el último ES disponible.
    Devuelve (date_intentada, texto)."""
    today = dt.date.today()
    last_err = None
    for back in range(0, LOOKBACK_DAYS + 1):
        d = today - dt.timedelta(days=back)
        if d.weekday() >= 5:           # sáb/dom: el JSDA no publica
            continue
        url = _url_for(d)
        try:
            r = _context().requests(provider="jsda", not_found_is_no_publication=True).get(
                url, headers={"User-Agent": UA, "Accept": "*/*"}, timeout=60)
            data = r.content
            if data and len(data) > 1000:
                return d, data.decode(ENCODING, "replace")
        except Exception as e:
            last_err = e
            continue
    raise RuntimeError("No encontré ningún ES*.csv del JSDA en los últimos %d días (%s)."
                       % (LOOKBACK_DAYS, last_err))


def _fetch_day(d):
    """t467u: el ES*.csv de UN día concreto, con la misma petición que fetch_latest_csv. None si ese día no hay
    fichero (festivo / sin publicación: el 404 es «sin publicación», no un fallo) o si la descarga no sirve."""
    url = _url_for(d)
    try:
        r = _context().requests(provider="jsda", not_found_is_no_publication=True).get(
            url, headers={"User-Agent": UA, "Accept": "*/*"}, timeout=60)
        data = r.content
        if data and len(data) > 1000:
            return data.decode(ENCODING, "replace")
    except Exception as e:                          # noqa: BLE001
        sys.stderr.write("[fill-gaps] aviso: %s sin fichero utilizable (%s)\n" % (d.isoformat(), type(e).__name__))
    return None


def last_csv_date(path):
    """t467u: fecha (date) de la última fila publicada de `path`, o None si no existe o no tiene filas."""
    best = None
    if os.path.exists(path):
        with open(path, "r", newline="") as f:
            for parts in csv.reader(f):
                if not parts:
                    continue
                head = parts[0].strip()
                if len(parts) >= 4 and len(head) == 8 and head.isdigit() and (best is None or head > best):
                    best = head
    return _pdate(best) if best else None


def fill_gap_results(after, upto, fetch_day=None):
    """t467u (orden de Sander 3-dic-2026): días con fichero oficial del JSDA que el CSV aún no tiene.
    Devuelve, ordenados por fecha, los results de los días hábiles con  after < día < upto  (extremos excluidos:
    `after` = última fila del CSV; `upto` = fecha del fichero más reciente, que ya calcula el camino diario).
    Mismo cálculo por día que el diario (parse_csv + compute): ni otra metodología ni nada inventado. Un día sin
    fichero (festivo) o sin datos suficientes se omite. Nunca devuelve fechas anteriores a `after` y no mira más
    allá de FILL_MAX_BACK_DAYS hacia atrás desde `upto`."""
    fetch_day = fetch_day or _fetch_day
    out, seen = [], set()
    d = after + dt.timedelta(days=1)
    while d < upto:
        if d.weekday() < 5 and (upto - d).days <= FILL_MAX_BACK_DAYS:
            text = fetch_day(d)
            if text is not None:
                try:
                    fd, jgbi, noms = parse_csv(text)
                    if after < fd < upto and fd not in seen:
                        out.append(compute(fd, jgbi, noms))
                        seen.add(fd)
                except Exception as e:              # noqa: BLE001
                    sys.stderr.write("[fill-gaps] aviso: %s no calculable (%s); se omite\n" % (d.isoformat(), e))
        d += dt.timedelta(days=1)
    return sorted(out, key=lambda r: r["date"])


# --------------------------------------------------------------------------- #
# PARSEO
# --------------------------------------------------------------------------- #
def _pdate(s):
    s = str(s).strip()
    if len(s) == 8 and s.isdigit():
        try:
            return dt.date(int(s[:4]), int(s[4:6]), int(s[6:8]))
        except ValueError:
            return None
    return None


def parse_csv(text):
    """Devuelve (file_date, jgbi, noms):
       jgbi = [(serie#, maturity, price)]  desde code 05
       noms = [(residual_y, compound_yield)]  desde code 02 (nominal con cupón)"""
    file_date = None
    jgbi, nom_rows = [], []
    for r in csv.reader(io.StringIO(text)):
        if len(r) < 8:
            continue
        code = r[1].strip()
        d0 = _pdate(r[0])
        if d0 and file_date is None:
            file_date = d0
        if code == "05":                       # JGBi (inflation-indexed)
            m = JGBI_NAME_RE.search(r[3] or "")
            mat = _pdate(r[4])
            try:
                price = float(r[7])
            except (TypeError, ValueError):
                continue
            if m and mat and 50.0 < price < 200.0:
                jgbi.append((int(m.group(1)), mat, price))
        elif code == "02":                      # JGB nominal con cupón
            mat = _pdate(r[4])
            try:
                cy = float(r[6])                # Average Compound Yield
            except (TypeError, ValueError):
                continue
            if mat and cy < 90.0:               # 999.999 = centinela
                nom_rows.append((mat, cy))
    if file_date is None:
        raise RuntimeError("PARSEO FALLIDO: no hallé fecha de fichero (col 0).")
    return file_date, jgbi, nom_rows


# --------------------------------------------------------------------------- #
# CÁLCULO
# --------------------------------------------------------------------------- #
def ytm_real(price, coupon_pct, maturity, settle, freq=2):
    """YTM real de un bono con cupón semestral. Bisección sobre el precio."""
    cfs, d = [], maturity
    while d > settle:
        cfs.append(d)
        m, y = d.month - 6, d.year
        if m <= 0:
            m += 12; y -= 1
        try:
            d = d.replace(year=y, month=m)
        except ValueError:
            d = d.replace(year=y, month=m, day=28)
    cfs.sort()
    c = coupon_pct / freq
    def pv(yld):
        tot = 0.0
        for cd in cfs:
            t = (cd - settle).days / 365.25
            cf = c + (100.0 if cd == maturity else 0.0)
            tot += cf / ((1 + yld / freq) ** (freq * t))
        return tot
    lo, hi = -0.15, 0.15
    for _ in range(100):
        mid = (lo + hi) / 2
        if pv(mid) > price:
            lo = mid
        else:
            hi = mid
    return mid * 100.0


def _interp_nom(nom_rows, settle, x=TARGET_TENOR_Y):
    pts = sorted((( (mat - settle).days / 365.25, cy) for mat, cy in nom_rows
                  if 0.5 < (mat - settle).days / 365.25 < 40))
    below = [p for p in pts if p[0] <= x]
    above = [p for p in pts if p[0] > x]
    if not (below and above):
        raise RuntimeError("NOM10 FALLIDO: la curva nominal no enmarca 10Y.")
    x0, y0 = below[-1]; x1, y1 = above[0]
    return y0 + (x - x0) * (y1 - y0) / (x1 - x0)


def compute(file_date, jgbi, nom_rows):
    if not jgbi:
        raise RuntimeError("CÁLCULO FALLIDO: no hallé filas JGBi (code 05).")
    settle = file_date
    newest_num = max(n for n, _, _ in jgbi)
    known = [(n, mat, pr) for (n, mat, pr) in jgbi if n in COUPONS]
    if not known:
        raise RuntimeError("CÁLCULO FALLIDO: ningún JGBi con cupón conocido (revisa COUPONS).")
    otr_num, otr_mat, otr_price = max(known, key=lambda t: t[0])
    if otr_num < newest_num:
        sys.stderr.write("[jpy] AVISO: existe JGBi #%d más nuevo SIN cupón en COUPONS. "
                         "Uso #%d (con cupón). Añade el cupón del #%d del Excel del MoF.\n"
                         % (newest_num, otr_num, newest_num))
    resid = (otr_mat - settle).days / 365.25
    if resid < OTR_MIN_RESID:
        sys.stderr.write("[jpy] AVISO: el on-the-run #%d tiene residual %.2fy (<%.1f). "
                         "¿Falta añadir un JGBi nuevo a COUPONS?\n" % (otr_num, resid, OTR_MIN_RESID))

    real10 = ytm_real(otr_price, COUPONS[otr_num], otr_mat, settle)
    nom10 = _interp_nom(nom_rows, settle)
    return {
        "date": file_date,
        "otr_num": otr_num, "otr_resid": resid, "otr_price": otr_price,
        "otr_coupon": COUPONS[otr_num],
        "NOM10": round(nom10, 4),
        "REAL10": round(real10, 4),
        "BE10": round(nom10 - real10, 4),
        "n_jgbi": len(jgbi), "n_nom": len(nom_rows),
    }


# --------------------------------------------------------------------------- #
# CSV idempotente + freshness gate
# --------------------------------------------------------------------------- #
HEADER_COMMENT = "# QUALITY=%s | %s | generated by fetch_jpy_real.py" % (QUALITY_TAG, SOURCE_NOTE)
COLS = ["DATE", "NOM10", "REAL10", "BE10"]
MEASURES = ("NOM10", "REAL10", "BE10")   # lote 3B (B3-1): una revisión de REAL10/BE10 con NOM10 igual también cuenta


def write_csv(result, path=OUT_CSV):
    datestr = result["date"].strftime("%Y%m%d")
    rows = {}
    if os.path.exists(path):
        with open(path, "r", newline="") as f:
            for parts in csv.reader(f):
                if not parts:
                    continue
                h = parts[0].strip()
                if h.startswith("#") or h == "DATE":
                    continue
                if len(parts) >= 4 and h.isdigit():
                    rows[h] = [p.strip() for p in parts[:4]]
    rows[datestr] = [datestr, "%g" % result["NOM10"], "%g" % result["REAL10"], "%g" % result["BE10"]]
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", newline="") as f:
        f.write(HEADER_COMMENT + "\n")
        w = csv.writer(f, lineterminator="\n")
        w.writerow(COLS)
        for k in sorted(rows):
            w.writerow(rows[k])
    return datestr


def render_csv_multi(results, path):
    """t467u: como render_csv, pero con varios results (huecos + día más reciente) en la misma pasada.
    Con un único result es byte a byte el contenido de siempre. Devuelve (fecha del último result, bytes)."""
    import io
    rows = {}
    if os.path.exists(path):
        with open(path, "r", newline="") as f:
            for parts in csv.reader(f):
                if not parts:
                    continue
                h = parts[0].strip()
                if h.startswith("#") or h == "DATE":
                    continue
                if len(parts) >= 4 and h.isdigit():
                    rows[h] = [p.strip() for p in parts[:4]]
    for result in results:
        k = result["date"].strftime("%Y%m%d")
        rows[k] = [k, "%g" % result["NOM10"], "%g" % result["REAL10"], "%g" % result["BE10"]]
    f = io.StringIO(newline="")
    f.write(HEADER_COMMENT + "\n")
    w = csv.writer(f, lineterminator="\n")
    w.writerow(COLS)
    for k in sorted(rows):
        w.writerow(rows[k])
    return results[-1]["date"].strftime("%Y%m%d"), f.getvalue().encode("utf-8")


def render_csv(result, path):
    """Mismo contenido byte a byte que el escritor write_csv (result, path), en memoria (lote 3B)."""
    return render_csv_multi([result], path)


def publish_results(results):
    """Lote 3B: fusión monótona + validación de la serie + escritura atómica (ver fetch_eur_real).
    t467u: `results` puede traer varios días (huecos posteriores a la última fila + el más reciente): TODOS salen
    en UNA sola publicación (un solo ctx.publish). Con un único result es exactamente el comportamiento anterior."""
    ctx = _context()
    name = os.path.basename(OUT_CSV)
    datestr, data = render_csv_multi(results, os.path.join(ctx.root, "data", name))
    return datestr, ctx.publish(name, data, revision_window=1,
                      measures=MEASURES)   # B3-1: la observación son las tres medidas


def publish_result(result):
    """Un solo día (compatibilidad): igual que publish_results([result])."""
    return publish_results([result])


def freshness_gate(result):
    age = (dt.date.today() - result["date"]).days
    if age > STALENESS_LIMIT_DAYS:
        sys.stderr.write("FRESHNESS GATE FALLO: fichero %s (%d días > %d). CI en rojo.\n"
                         % (result["date"].isoformat(), age, STALENESS_LIMIT_DAYS))
        return False
    return True


def _summary(res):
    print("Fecha fichero : %s" % res["date"].isoformat())
    print("On-the-run    : JGBi #%d  resid %.2fy  cupón %.3f%%  precio %.2f"
          % (res["otr_num"], res["otr_resid"], res["otr_coupon"], res["otr_price"]))
    print("JGBi en hoja  : %d   |   nominales (code 02): %d" % (res["n_jgbi"], res["n_nom"]))
    print("-> NOM10  = %.3f%%" % res["NOM10"])
    print("-> REAL10 = %.3f%%  (on-the-run JGBi)" % res["REAL10"])
    print("-> BE10   = %.3f%%  (= NOM10 - REAL10)" % res["BE10"])


# --------------------------------------------------------------------------- #
# MAIN
# --------------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser(description="JPY real 10Y + BEI diario (JGBi on-the-run, JSDA)")
    ap.add_argument("--test", metavar="CSV", help="valida contra un ES*.csv local (no red, no escribe)")
    ap.add_argument("--dry-run", action="store_true", help="baja+calcula, imprime, NO escribe")
    args = ap.parse_args()

    if args.test:
        text = open(args.test, encoding=ENCODING, errors="replace").read()
        fd, jgbi, noms = parse_csv(text)
        _summary(compute(fd, jgbi, noms))
        print("\n[--test] OK (no se escribió CSV).")
        return 0

    try:
        fd, text = fetch_latest_csv()
        sys.stderr.write("[jpy] usando ES de %s\n" % fd.isoformat())
        fd2, jgbi, noms = parse_csv(text)
        res = compute(fd2, jgbi, noms)
    except Exception as e:                          # lote 3B: el fallo queda registrado (antes: traza sin registro)
        sys.stderr.write("ERROR: %s\n" % e)
        if args.dry_run:
            raise
        return _context().finish(1)
    _summary(res)
    if not freshness_gate(res):
        if args.dry_run:
            return 1
        _context().fail("fuente sin actualizar: el último ES*.csv del JSDA es de %s (límite %d días)"
                        % (res["date"].isoformat(), STALENESS_LIMIT_DAYS))
        return _context().finish(1)
    # t467u: días con fichero oficial POSTERIORES a la última fila del CSV y anteriores al fichero más reciente.
    # Nunca anteriores a la última fila. Un fallo aquí no impide publicar el día más reciente (como hasta ahora).
    fills = []
    try:
        last = last_csv_date(os.path.join(_context().root, "data", os.path.basename(OUT_CSV)))
        if last is not None and last < res["date"]:
            fills = fill_gap_results(last, res["date"])
    except Exception as e:                          # noqa: BLE001
        sys.stderr.write("[fill-gaps] aviso: no se pudieron calcular los días intermedios (%s); "
                         "se publica solo el fichero más reciente\n" % e)
        fills = []
    if fills:
        print("\nRelleno de huecos: %d día(s) posteriores a la última fila del CSV: %s"
              % (len(fills), ", ".join(r["date"].strftime("%Y%m%d") for r in fills)))
    if args.dry_run:
        print("\n[--dry-run] OK (no se escribió CSV).")
        return 0
    ds, rep = publish_results(fills + [res])
    print("\nPublicación %s -> fila %s: %s %s" % (OUT_CSV, ds, rep["status"], rep.get("detail", "")))
    return _context().finish(0)


if __name__ == "__main__":
    sys.exit(main())
