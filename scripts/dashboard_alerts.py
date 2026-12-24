#!/usr/bin/env python3
"""
G8 Macro Pipeline — dashboard_alerts.py  v2.6  (2026-10-01) — Acta P-1: coherencia tipo a un día ↔ oficial · §01-b E2: S01B.json PROVISIONAL etiquetado (sin eventos) · v2.4 §01-b CTF (evento ≠ envío) · §03 TP/NOM renombrado (D5)
=============================================================
Un mensaje de Telegram al día, SOLO si algo cambió en el dashboard.
Lee los ficheros que ya están en el repo (cero descargas, cero coste) y
compara contra su propio estado anterior (data/alerts/state.json).

Doctrina
  · Regla 8: ningún umbral inventado. Los umbrales de nivel son los que el
    dashboard ya pinta (floor badges 2/10 bp, |z|>2, TP/NOM 60%, COT
    thresholds del JSON). Los umbrales de MOVIMIENTO son percentiles rolling
    252 obs de la propia serie (P95 de |Δ|), medidos cada día.
  · Histéresis (Schmitt): un estado entra en P95 y sale en P90; |z| entra en
    2.0 y sale en 1.5. Nunca parpadea, nunca repite "sigue alto".
  · Solo se avisa en el CAMBIO de estado. Sin cambios → no se envía nada.
  · Ley 2 (fallos ruidosos): un fichero ausente/ilegible se reporta como
    línea DQM, jamás se silencia. El notificador nunca rompe el pipeline
    (exit 0 siempre).

Uso
  python3 scripts/dashboard_alerts.py            # normal (envía si hay cambios)
  python3 scripts/dashboard_alerts.py --dry-run  # imprime, no envía, no guarda estado
  python3 scripts/dashboard_alerts.py --baseline # fija el estado actual y envía un resumen
Secrets (env): TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID  (los mismos del G8 Port Run)

v1.1: formato en bloques legibles (varios mensajes si hace falta); walls desde la
      CADENA COMPLETA (data/options/canonical/<sesión>/<root>.csv), no del resumen:
      pin · call wall · put wall · corredor · top-OI · distancias · DTE · Δ vs sesión
      anterior · siguiente mensual cuando el front vence en ≤7 días.

v1.6 (corregido 2026-10-05): constantes trimestrales NZD/CHF retiradas del brief.
      Sin fuente admisible, BE/REAL quedan no disponibles; máximo mensual.
      Cuando existe RY_G8_NZD.csv (linkers NZ IIB, real_yields_g8.py v1.1) NZD entra por la
      vía genérica (flag "REAL IIB (B2)"); TP flag según el fichero ACM (real K=3 o SYNTH).
      Walls del brief = la fila de §06 (strikes C/P OI≥100, front OI + Δ1D, top-3 walls)
      en convención de usuario, además de pin/call/put del mapa operable.

v1.7: CHF activado como NZD — §02 floor SARON − policy (CHF_SARON.csv), NOM 10Y SNB
      diario (CHF_NOM_10Y.csv), TP del ACM real (ACM_G8_CHF.csv con QUALITY; NOWCAST =
      filas puente con el 10Y del RSS hasta que el SNB publique la curva del mes).

v1.8: auditoría institucional — check_dqm lee la última fecha de CUALQUIER CSV del registry
      (los RY_G8_* con NOM10 no se vigilaban); §01 vs USD incluye CHF; los feeds del Mac
      (NZD B2, IIB, SNB curva/SARON/10Y, ACM NZD/CHF, RY NZD) entran en sources/registry.csv
      con presupuesto → un Mac apagado dispara Salud STALE/DEAD por Telegram.

v2.3: §07 Factor USD (ACTA_UF1): check_factor — cambio de banda de dispersión (COMÚN/MIXTO/
      DISPERSO, ya con histéresis en usd_factor.py), |z21| del factor cruza 2 (sale en 1.5,
      Schmitt), libro con cuota sobre la cesta > 0.80 (sale en 0.70), bandera COLA. Todas
      convenciones pre-registradas en el acta; contexto, no voto. Bullet §07 en el brief.
v2.2: §06b Cross Walls retirada del dashboard y del pipeline (17-sep-2026, decisión del operador).
v1.9: §01 diferencial REAL 10Y vs USD (linkers: EUR GBP JPY CAD AUD NZD) — columna en el
      libro G8, bullet propio y alerta (|z| 252d histéresis, |Δ1w| P95). CHF fuera (BE constante).

v1.2: escribe data/alerts/brief.json — la MISMA lectura que el Telegram, para el §00
      del dashboard (el navegador solo pinta; no calcula). Fechas futuras (IORB
      efectivo del lunes) se recortan a hoy para la frescura.

Secciones cubiertas (todas las divisas con dato en repo)
  §02 floor spreads   USD EUR GBP JPY CAD AUD NZD CHF   badge AMPLE/TIGHT/PRESSURE · |z| 252d
  §02 policy rates    USD(IORB) EUR(DFR) GBP JPY CHF AUD CAD(BoC) NZD(OCR)   cambio de tasa
  §03 term premium    USD EUR JPY GBP CAD AUD   |ΔTP 1d| > P95 · TP/NOM cruza 60 %
  §01 spread vs USD   EUR JPY GBP CAD AUD NZD CHF (NOM10 − NOM10_USD)   |z| 252d · |Δ1w| > P95
  §01 REAL vs USD     EUR JPY GBP CAD AUD NZD (REAL10 − REAL10_USD, linkers)   |z| 252d · |Δ1w| > P95
  §04/§05 metales     XAU XAG   cambio de régimen · MDP z cruza ±2 · |Δz sem| > P95
  §06 strike walls    EUR JPY GBP AUD CAD CHF   nueva sesión: tarjeta completa + cambios
  COT · fuera de la página             7 divisas + USD + XAU/XAG   nuevo reporte: cambios de estado / EXT
  Salud DQM             frescura de los feeds del repo (presupuesto de sources/registry.csv)
"""
import csv
import copy
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_LOG_OMIT = re.compile(
    r"walls|strike|\boi\b|\bpin\b|call wall|put wall|iv30|rr25|bf25|\bsettle\b|percentil|volumen|\bvolume\b",
    re.I,
)


def _log_ok(text):
    return _LOG_OMIT.search(text or "") is None


try:
    from notify_telegram import send as tg_send
except Exception:                       # pragma: no cover
    def tg_send(text):
        if _log_ok(text):
            print("telegram: notify_telegram.py not importable — message:\n" + text)
        else:
            print("telegram: notify_telegram.py not importable — cuerpo omitido del log")
        return False

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
STATE_PATH = os.path.join(DATA, "alerts", "state.json")
REGISTRY = os.path.join(ROOT, "sources", "registry.csv")

# ── umbrales de NIVEL: los del dashboard (index.html), no inventados ─────────
FLOOR_TIGHT_BP, FLOOR_PRESS_BP = 2.0, 10.0          # §02 badges
Z_IN, Z_OUT = 2.0, 1.5                              # |z| histéresis
TPNOM_IN, TPNOM_OUT = 0.60, 0.55                    # HEURÍSTICO (no validado): TP/NOM supera el umbral configurado (D5 §01-b, 19-sep-2026)
MDP_IN, MDP_OUT = 2.0, 1.5                          # §04/§05 mdp_z
# ── umbrales de MOVIMIENTO: percentiles rolling, medidos ─────────────────────
WIN = 252
P_IN, P_OUT = 95.0, 90.0
# ── walls ────────────────────────────────────────────────────────────────────
WALL_NEAR_PCT = 0.005                               # spot a <0.5 % de un wall
OI_FRONT_JUMP = 0.15                                # |Δ OI front| > 15 %
INV = {"JPY", "CAD", "CHF"}                         # CME cotiza XXX/USD; tú operas USD/XXX
PAIR = {"EUR": "EUR/USD", "JPY": "USD/JPY", "GBP": "GBP/USD",
        "AUD": "AUD/USD", "CAD": "USD/CAD", "CHF": "USD/CHF"}

TODAY = datetime.now(timezone.utc).date()
OPTIONAL_FILES = {"NZD_CASH_ON.csv", "NZD_BOND_10Y.csv", "ACM_G8_NZD.csv", "CHF_SARON.csv", "CHF_NOM_10Y.csv"}   # escritos por el fetch local del Mac
NOTES = []            # líneas DQM / problemas de lectura


# ═════════════════════════════════════════════════════════════════════════════
# utilidades
# ═════════════════════════════════════════════════════════════════════════════
def note(msg):
    NOTES.append(msg)


def read_series(name, col="CLOSE", datecol="DATE"):
    """CSV del repo → list[(date, float)] ordenada. Ignora líneas '#'. None si falla."""
    p = os.path.join(DATA, name)
    if not os.path.exists(p):
        if name not in OPTIONAL_FILES:          # feeds opcionales (p.ej. B2 local) no hacen ruido
            note("DQM · %s ausente" % name)
        return None
    out = []
    try:
        with open(p, encoding="utf-8", errors="ignore") as fh:
            rows = [l for l in fh if l.strip() and not l.startswith("#")]
        for r in csv.DictReader(rows):
            # v1.4: RBNZ B2 files are Date,Value (ISO) — accept both shapes
            d = (r.get(datecol) or r.get("Date") or "").strip().replace("-", "")[:8]
            v = r.get(col) if r.get(col) not in (None, "") else r.get("Value")
            if len(d) != 8 or v in (None, "", "NA", "nan"):
                continue
            try:
                out.append((date(int(d[:4]), int(d[4:6]), int(d[6:8])), float(v)))
            except ValueError:
                continue
    except Exception as e:
        note("DQM · %s ilegible (%s)" % (name, e))
        return None
    out.sort()
    return out or None


def last_row_status(name):
    """Status of the last dated row in a repo CSV (PROXY / '' / None if unreadable)."""
    path = os.path.join(DATA, name)
    if not os.path.exists(path):
        return None
    last = None
    try:
        with open(path, encoding="utf-8", errors="ignore") as fh:
            rows = [l for l in fh if l.strip() and not l.startswith("#")]
        for r in csv.DictReader(rows):
            d = (r.get("DATE") or r.get("Date") or "").strip().replace("-", "")[:8]
            if len(d) != 8:
                continue
            last = (d, (r.get("Status") or "").strip().upper())
    except Exception:
        return None
    return last[1] if last else None


def read_json(name):
    p = os.path.join(DATA, name)
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception as e:
        note("DQM · %s ilegible (%s)" % (name, e))
        return None


def pct(values, q):
    """Percentil q (0-100) por interpolación lineal sobre la lista (≥30 obs)."""
    v = sorted(x for x in values if x is not None)
    if len(v) < 30:
        return None
    k = (len(v) - 1) * q / 100.0
    f, c = int(k), min(int(k) + 1, len(v) - 1)
    return v[f] + (v[c] - v[f]) * (k - f)


def zscore(series_vals):
    win = series_vals[-WIN:]
    if len(win) < 60:
        return None
    mu = sum(win) / len(win)
    sd = (sum((x - mu) ** 2 for x in win) / len(win)) ** 0.5
    return None if sd < 1e-9 else (win[-1] - mu) / sd


def ffill_join(a, b):
    """Alinea b (forward-fill) sobre la rejilla de fechas de a → list[(d, va, vb)]."""
    out, bi, last = [], 0, None
    for d, va in a:
        while bi < len(b) and b[bi][0] <= d:
            last = b[bi][1]
            bi += 1
        if last is not None:
            out.append((d, va, last))
    return out


# v2.5.1 (auditoría 24-sep-2026): la Salud del navegador descuenta una unión de festivos G8 y este DQM no, así que
# el brief marcaba STALE lo que la Salud daba LIVE (p.ej. TONA en la Silver Week japonesa 21-23 sep). Misma unión.
G8_HOLIDAYS = {
    "2025-01-01", "2025-01-20", "2025-02-17", "2025-04-18", "2025-04-21", "2025-05-05", "2025-05-26", "2025-06-19",
    "2025-07-04", "2025-08-04", "2025-08-25", "2025-09-01", "2025-10-13", "2025-11-11", "2025-11-27", "2025-12-25",
    "2025-12-26",
    "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-04-06", "2026-05-04", "2026-05-25", "2026-06-19",
    "2026-07-03", "2026-08-03", "2026-08-31", "2026-09-07", "2026-10-12", "2026-11-11", "2026-11-26", "2026-12-25",
    "2026-12-28", "2026-01-12", "2026-02-11", "2026-02-23", "2026-03-20", "2026-04-29", "2026-05-05", "2026-05-06",
    "2026-07-20", "2026-09-21", "2026-09-22", "2026-09-23", "2026-11-03", "2026-11-23",
    "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-03-29", "2027-05-03", "2027-05-31", "2027-06-18",
    "2027-07-05", "2027-08-02", "2027-08-30", "2027-09-06", "2027-10-11", "2027-11-11", "2027-11-25", "2027-12-27",
    "2027-12-28", "2027-01-11", "2027-02-11", "2027-02-23", "2027-03-22", "2027-04-29", "2027-05-04", "2027-05-05",
    "2027-07-19", "2027-09-20", "2027-09-23", "2027-11-03", "2027-11-23",
}


def bdays_between(d0, d1):
    if d0 >= d1:
        return 0                                   # fecha futura/hoy (p.ej. IORB efectivo) = fresco
    n, d = 0, d0
    while d < d1:
        d += timedelta(days=1)
        if d.weekday() < 5 and d.isoformat() not in G8_HOLIDAYS:
            n += 1
    return n


def band_z(z, prev, series_vals=None):
    """Estado de |z| con histéresis: '' | 'HI' | 'LO'."""
    if z is None:
        # F1 OWNER: a known flat window is no extreme. Insufficient/missing data
        # keeps the previous band; scalar MDP readers retain their existing rule.
        win = series_vals[-WIN:] if series_vals is not None else []
        if len(win) >= 60:
            mu = sum(win) / len(win)
            sd = (sum((x - mu) ** 2 for x in win) / len(win)) ** 0.5
            if sd < 1e-9:
                return ""
        return prev or ""
    if prev in ("HI", "LO"):
        return prev if abs(z) >= Z_OUT else ""
    return "HI" if z >= Z_IN else "LO" if z <= -Z_IN else ""


def band_pct(val_abs, hist_abs, prev):
    """Estado 'EXT' si |Δ| supera P95 (sale por debajo de P90)."""
    p_in, p_out = pct(hist_abs, P_IN), pct(hist_abs, P_OUT)
    if p_in is None:
        return prev or "", None
    if prev == "EXT":
        return ("EXT" if val_abs >= p_out else ""), p_in
    return ("EXT" if val_abs >= p_in else ""), p_in


def fmt_sign(x, nd=1, unit=""):
    return ("%+." + str(nd) + "f%s") % (x, unit)


def rank_pct(val, hist):
    v = sorted(x for x in hist if x is not None)
    if not v:
        return None
    return 100.0 * sum(1 for x in v if x <= val) / len(v)


# ═════════════════════════════════════════════════════════════════════════════
# §02 floor spreads
# ═════════════════════════════════════════════════════════════════════════════
FLOORS = [("USD", "SOFR.csv", "FLOOR_USD.csv", "IORB"),
          ("EUR", "ESTR.csv", "FLOOR_EUR.csv", "DFR"),
          ("GBP", "SONIA.csv", "GB_POLICY.csv", "Bank Rate"),
          ("JPY", "TONA.csv", "JP_POLICY.csv", "Policy Rate"),
          ("CAD", "CORRA.csv", "FLOOR_CAD.csv", "BoC Target"),
          ("AUD", "AONIA.csv", "AU_POLICY.csv", "Cash Rate"),
          ("NZD", "NZD_CASH_ON.csv", "NZD_OCR.csv", "OCR (floor puro)"),
          # v1.7: CHF — SARON (SNB zirepo + RSS, fetch local Mac) vs SNB policy rate (BIS).
          # Remuneración escalonada del SNB (policy hasta el umbral, policy − 25 pb por encima).
          ("CHF", "CHF_SARON.csv", "CH_POLICY.csv", "SNB policy rate")]


def floor_badge(bp):
    # (2.77 - 2.75) * 100 = 2.0000000000000018: se quita el ruido binario antes de comparar con el umbral.
    # 4 decimales de pb: un +2.01 real sigue siendo TIGHT. Misma regla en docs/index.html (row).
    bp = round(bp, 4)
    return "PRESSURE" if bp > FLOOR_PRESS_BP else "TIGHT" if bp > FLOOR_TIGHT_BP else "AMPLE"


def _floor_bp(v):
    """«+1.2 bp», o «NA» si el floor es PROXY/NA y no tiene último valor (last=None)."""
    last = v.get("last")
    return "NA" if last is None else "%+.1f bp" % last


def check_floors(st, lines):
    s = st.setdefault("floors", {})
    for ccy, rfr, flr, ref in FLOORS:
        a, b = read_series(rfr), read_series(flr)
        if not a or not b:
            continue
        sp = [(d, (va - vb) * 100.0) for d, va, vb in ffill_join(a, b)]
        if not sp:
            continue
        # t331u: a PROXY overnight (NZD_CASH_ON = OCR) must not print a 0 bp spread.
        if last_row_status(rfr) == "PROXY":
            prev = s.get(ccy, {})
            if prev.get("badge") and prev.get("badge") != "NA":
                lines.append("§02 %s %s−%s NA · PROXY (diferencial overnight−oficial en blanco)" % (ccy, rfr[:-4], ref))
            s[ccy] = {"badge": "NA", "zband": "", "last": None, "date": sp[-1][0].isoformat(), "proxy": True}
            continue
        vals = [v for _, v in sp]
        last, z = vals[-1], zscore(vals)
        badge = floor_badge(last)
        prev = s.get(ccy, {})
        zb = band_z(z, prev.get("zband"), vals)
        chg = []
        if prev.get("badge") and prev["badge"] != badge:
            chg.append("%s → %s" % (prev["badge"], badge))
        if prev.get("zband", "") != zb and zb:
            chg.append("z %+.1f (%s)" % (z, "extremo alto" if zb == "HI" else "extremo bajo"))
        elif prev.get("zband") in ("HI", "LO") and not zb:
            chg.append("z %+.1f normaliza" % (z if z is not None else 0.0))
        if chg:
            lines.append("§02 %s %s−%s %+.1f bp · %s" % (ccy, rfr[:-4], ref, last, " · ".join(chg)))
        s[ccy] = {"badge": badge, "zband": zb, "last": round(last, 2), "date": sp[-1][0].isoformat()}


# ═════════════════════════════════════════════════════════════════════════════
# Salud coherencia tipo a un día ↔ tipo oficial (Acta P-1, 2026-10-01)
# ═════════════════════════════════════════════════════════════════════════════
# El BIS publica los tipos oficiales con retraso: el 24-sep TONA saltó a 1.227 y JP_POLICY siguió en 1.00 una
# semana, sin que el DQM de frescura lo viera (presupuesto 40 bd). Regla: si el diferencial tipo a un día − oficial
# se aparta más de POLICY_GAP_BP de su mediana de las POLICY_MED_N observaciones anteriores durante
# POLICY_GAP_DAYS observaciones seguidas, el tipo oficial es SOSPECHOSO (probable decisión no recogida).
POLICY_GAP_BP, POLICY_GAP_DAYS, POLICY_MED_N = 15.0, 2, 20


def check_policy_coherence(st, lines):
    s = st.setdefault("policy_coherence", {})
    for ccy, rfr, flr, ref in FLOORS:
        a, b = read_series(rfr), read_series(flr)
        if not a or not b:
            continue
        sp = [(d, (va - vb) * 100.0) for d, va, vb in ffill_join(a, b)]
        if len(sp) < POLICY_MED_N + POLICY_GAP_DAYS:
            continue
        if last_row_status(rfr) == "PROXY":
            s[ccy] = {"status": "NA", "proxy": True}
            continue
        base = sorted(v for _, v in sp[-(POLICY_MED_N + POLICY_GAP_DAYS):-POLICY_GAP_DAYS])
        med = base[len(base) // 2]
        recent = sp[-POLICY_GAP_DAYS:]
        bad = all(abs(v - med) > POLICY_GAP_BP for _, v in recent)
        status = "SUSPECT" if bad else "OK"
        if bad:
            note("DQM · %s %s sospechoso: %s − %s %+.1f bp vs mediana %+.1f bp (¿decisión no recogida?)"
                 % (ccy, flr[:-4], rfr[:-4], flr[:-4], recent[-1][1], med))
        prev = s.get(ccy, {}).get("status")
        if prev and prev != status:
            lines.append("Salud %s %s: %s → %s (%s − oficial %+.1f bp, mediana %+.1f bp)"
                         % (ccy, flr[:-4], prev, status, rfr[:-4], recent[-1][1], med))
        s[ccy] = {"status": status, "gap_bp": round(recent[-1][1], 2), "median_bp": round(med, 2),
                  "date": recent[-1][0].isoformat()}


# ═════════════════════════════════════════════════════════════════════════════
# §02 policy rates
# ═════════════════════════════════════════════════════════════════════════════
POLICY = [("USD", "FLOOR_USD.csv", "Fed IORB"), ("EUR", "FLOOR_EUR.csv", "ECB DFR"),
          ("GBP", "GB_POLICY.csv", "BoE Bank Rate"), ("JPY", "JP_POLICY.csv", "BoJ Policy Rate"),
          ("CHF", "CH_POLICY.csv", "SNB Policy Rate"), ("AUD", "AU_POLICY.csv", "RBA Cash Rate"),
          ("CAD", "FLOOR_CAD.csv", "BoC Target"), ("NZD", "NZD_OCR.csv", "RBNZ OCR")]


def check_policy(st, lines):
    s = st.setdefault("policy", {})
    for ccy, f, label in POLICY:
        ser = read_series(f)
        # Official sources can preannounce effective dates (e.g. FRED IORB).
        # Retain source history, but never report a future rate as current.
        ser = [(d, v) for d, v in (ser or []) if d <= datetime.now(timezone.utc).date()]
        if not ser:
            continue
        last_d, last_v = ser[-1]
        prev = s.get(ccy)
        if prev and abs(prev["v"] - last_v) > 1e-6:
            lines.append("§02 %s %s: %.2f → %.2f (%+.0f bp) · %s"
                         % (ccy, label, prev["v"], last_v, (last_v - prev["v"]) * 100, last_d.isoformat()))
        s[ccy] = {"v": last_v, "date": last_d.isoformat()}


# ═════════════════════════════════════════════════════════════════════════════
# §03 term premium ACM  +  §01 spread vs USD
# ═════════════════════════════════════════════════════════════════════════════
ACM_CCY = ["USD", "EUR", "JPY", "GBP", "CAD", "AUD", "NZD", "CHF"]   # NZD real K=3 (o SYNTH), CHF real K=3 (SNB curve) o congelado


def check_tp(st, lines):
    s = st.setdefault("tp", {})
    for ccy in ACM_CCY:
        tp = read_series("ACM_G8_%s.csv" % ccy, col="TP10")
        y10 = read_series("ACM_G8_%s.csv" % ccy, col="Y10_FIT")
        if not tp or len(tp) < 40:
            continue
        vals = [v for _, v in tp]
        d1 = [(vals[i] - vals[i - 1]) * 100 for i in range(1, len(vals))]      # bp
        hist = [abs(x) for x in d1[-WIN:]]
        last_d1 = d1[-1]
        prev = s.get(ccy, {})
        band, p95 = band_pct(abs(last_d1), hist, prev.get("band"))
        # TP / NOM (elemento 0 de la firma fiscal)
        ratio = None
        if y10 and abs(y10[-1][1]) > 1e-9:
            ratio = vals[-1] / y10[-1][1]
        fis_prev = prev.get("fiscal", False)
        fis = fis_prev
        if ratio is not None:
            fis = (ratio >= TPNOM_OUT) if fis_prev else (ratio >= TPNOM_IN)
        chg = []
        if band == "EXT" and prev.get("band") != "EXT":
            chg.append("ΔTP 1d %+.0f bp — P%.0f (umbral P95 = %.0f bp)"
                       % (last_d1, rank_pct(abs(last_d1), hist) or 0, p95 or 0))
        if ratio is not None and fis != fis_prev:
            chg.append("TP/NOM %.0f %% %s el umbral configurado (%.0f/%.0f %%, heurístico)%s" % (
                ratio * 100, "supera ▲" if fis else "vuelve bajo ▼", TPNOM_IN * 100, TPNOM_OUT * 100,
                " · nominal negativo o próximo a cero: cociente poco informativo" if y10[-1][1] < 0.5 else ""))
        if chg:
            lines.append("§03 %s TP %.2f %% · %s" % (ccy, vals[-1], " · ".join(chg)))
        s[ccy] = {"band": band, "fiscal": fis, "tp": round(vals[-1], 4),
                  "ratio": None if ratio is None else round(ratio, 3), "date": tp[-1][0].isoformat()}


def check_vs_usd(st, lines):
    s = st.setdefault("vs_usd", {})
    usd = read_series("RY_G8_USD.csv", col="NOM10")
    if not usd:
        return
    for ccy in ["EUR", "JPY", "GBP", "CAD", "AUD", "NZD", "CHF"]:
        if ccy == "NZD":
            nom = read_series("NZD_BOND_10Y.csv", col="Value", datecol="Date")
        elif ccy == "CHF":
            nom = read_series("CHF_NOM_10Y.csv", col="Value", datecol="Date")   # v1.8: SNB spot (Mac fetch)
        else:
            nom = read_series("RY_G8_%s.csv" % ccy, col="NOM10")
        if ccy in ("NZD", "CHF") and nom and bdays_between(nom[-1][0], TODAY) > 7:
            nom = None                                  # fetch local rancio: no fabricar z sobre dato viejo
        if not nom:
            continue
        sp = [(d, va - vb) for d, va, vb in ffill_join(nom, usd)]          # pp, + = rinde más que USD
        if len(sp) < 60:
            continue
        vals = [v for _, v in sp]
        z = zscore(vals)
        d1w = [(vals[i] - vals[i - 5]) * 100 for i in range(5, len(vals))]  # bp/semana
        hist = [abs(x) for x in d1w[-WIN:]]
        prev = s.get(ccy, {})
        zb = band_z(z, prev.get("zband"), vals)
        mb, p95 = band_pct(abs(d1w[-1]), hist, prev.get("mband"))
        chg = []
        if zb and prev.get("zband", "") != zb:
            chg.append("z %+.1f — %s de su año" % (z, "techo" if zb == "HI" else "suelo"))
        elif prev.get("zband") in ("HI", "LO") and not zb:
            chg.append("z %+.1f normaliza" % (z or 0.0))
        if mb == "EXT" and prev.get("mband") != "EXT":
            chg.append("Δ1w %+.0f bp — P%.0f" % (d1w[-1], rank_pct(abs(d1w[-1]), hist) or 0))
        if chg:
            lines.append("§01 %s−USD 10Y %+.0f bp · %s" % (ccy, vals[-1] * 100, " · ".join(chg)))
        s[ccy] = {"zband": zb, "mband": mb, "spread_bp": round(vals[-1] * 100, 1), "date": sp[-1][0].isoformat()}


# ═════════════════════════════════════════════════════════════════════════════
# §01 diferencial REAL 10Y vs USD (v1.9) — el driver limpio de FX: REAL10_ccy − REAL10_USD
# Solo divisas con linker de mercado (RY_G8_*): EUR GBP JPY CAD AUD NZD. CHF no (BE constante).
# Misma mecánica que el nominal: |z| 252d con histéresis · |Δ1w| > P95 rolling.
# ═════════════════════════════════════════════════════════════════════════════
REAL_CCY = ["EUR", "JPY", "GBP", "CAD", "AUD", "NZD"]


def check_real_vs_usd(st, lines):
    s = st.setdefault("real_vs_usd", {})
    usd = read_series("RY_G8_USD.csv", col="REAL10")
    if not usd:
        return
    for ccy in REAL_CCY:
        real = read_series("RY_G8_%s.csv" % ccy, col="REAL10")
        if ccy == "NZD" and real and bdays_between(real[-1][0], TODAY) > 10:
            real = None                                 # linkers NZ rancios: sin z sobre dato viejo
        if not real:
            continue
        sp = [(d, va - vb) for d, va, vb in ffill_join(real, usd)]         # pp, + = real más alto que USD
        if len(sp) < 60:
            continue
        vals = [v for _, v in sp]
        z = zscore(vals)
        d1w = [(vals[i] - vals[i - 5]) * 100 for i in range(5, len(vals))]  # bp/semana
        hist = [abs(x) for x in d1w[-WIN:]]
        prev = s.get(ccy, {})
        zb = band_z(z, prev.get("zband"), vals)
        mb, p95 = band_pct(abs(d1w[-1]), hist, prev.get("mband"))
        chg = []
        if zb and prev.get("zband", "") != zb:
            chg.append("z %+.1f — %s de su año" % (z, "techo" if zb == "HI" else "suelo"))
        elif prev.get("zband") in ("HI", "LO") and not zb:
            chg.append("z %+.1f normaliza" % (z or 0.0))
        if mb == "EXT" and prev.get("mband") != "EXT":
            chg.append("Δ1w %+.0f bp — P%.0f" % (d1w[-1], rank_pct(abs(d1w[-1]), hist) or 0))
        if chg:
            lines.append("§01 %s−USD REAL 10Y %+.0f bp · %s" % (ccy, vals[-1] * 100, " · ".join(chg)))
        s[ccy] = {"zband": zb, "mband": mb, "spread_bp": round(vals[-1] * 100, 1), "z": None if z is None else round(z, 2),
                  "d1w_bp": round(d1w[-1], 1), "date": sp[-1][0].isoformat()}


# ═════════════════════════════════════════════════════════════════════════════
# §04/§05 metales MDP
# ═════════════════════════════════════════════════════════════════════════════
def metals_display_breaches(cur):
    """Mismos umbrales institucionales de display-gate que metals.js (renderMetal)."""
    if not isinstance(cur, dict):
        return []
    breaches = []
    vr = cur.get("var_ratio")
    hl = cur.get("halflife")
    ic = cur.get("ic_8w")
    ht = cur.get("hit_8w")
    if isinstance(vr, (int, float)) and vr > 1.0:
        breaches.append("var-ratio %.2f >1" % vr)
    if isinstance(hl, (int, float)) and hl > 156:
        breaches.append("half-life %.0fw >156" % round(hl))
    if isinstance(ic, (int, float)) and ic < 0.10:
        breaches.append("IC8w %.2f <0.10" % ic)
    if isinstance(ht, (int, float)) and ht < 0.52:
        breaches.append("hit8w %.0f%% <52%%" % round(100.0 * ht))
    return breaches


def metal_phrase(m, cur):
    """Texto único del estado de un metal (aviso, resumen de Telegram y brief). Si el régimen no es válido
    (regime_valid=false en MFV_G8_state.json) se dice primero y la z queda solo para análisis. Solo texto."""
    z = cur.get("z")
    z = cur.get("mdp_z") if z is None else z
    if cur.get("regime_valid") is False:
        why = " (sin cointegración)" if cur.get("coint_ok") is False else ""
        return "%s RÉGIMEN NO VÁLIDO%s · z %+.2f solo para análisis" % (m, why, z or 0.0)
    return "%s z %+.2f %s" % (m, z or 0.0, cur.get("regime"))


def dispersion_phrase(d):
    """Banda confirmada y, si la zona de hoy es otra, la candidata con su cuenta. Solo texto."""
    c = d.get("candidate") or {}
    if c.get("band") and c["band"] != d.get("band"):
        return "%s confirmada, candidata %s %s/%s (p%s)" % (d.get("band") or "NA", c["band"], c.get("sessions"),
                                                            c.get("needed"), d.get("D_pct"))
    return "%s p%s" % (d.get("band") or "NA", d.get("D_pct"))


def check_metals(st, lines):
    s = st.setdefault("metals", {})
    js = read_json("MFV_G8_state.json")
    if not js:
        return
    for m in ("XAU", "XAG"):
        cur = (js.get("metals") or {}).get(m)
        if not cur:
            continue
        ser = read_series("MFV_G8_%s.csv" % m, col="MDP_Z")
        z = cur.get("mdp_z")
        prev = s.get(m, {})
        zb = band_z(z, prev.get("zband"))
        breaches = metals_display_breaches(cur)
        disp_q = "REVIEW" if breaches else cur.get("quality")
        chg = []
        if prev.get("regime") and prev["regime"] != cur.get("regime"):
            chg.append("régimen %s → %s" % (prev["regime"], cur.get("regime")))
        if zb and prev.get("zband", "") != zb:
            chg.append("MDP z %+.2f cruza %s" % (z, "+2 (caro vs ancla NFA)" if zb == "HI" else "−2 (barato vs ancla NFA)"))
        elif prev.get("zband") in ("HI", "LO") and not zb:
            chg.append("MDP z %+.2f normaliza" % (z or 0.0))
        if ser and len(ser) > 40:
            dz = [ser[i][1] - ser[i - 1][1] for i in range(1, len(ser))]
            hist = [abs(x) for x in dz[-WIN:]]
            mb, _ = band_pct(abs(dz[-1]), hist, prev.get("mband"))
            if mb == "EXT" and prev.get("mband") != "EXT" and ser[-1][0].isoformat() != prev.get("date"):
                chg.append("Δz semana %+.2f — P%.0f" % (dz[-1], rank_pct(abs(dz[-1]), hist) or 0))
        else:
            mb = prev.get("mband", "")
        if prev.get("quality") and prev["quality"] != cur.get("quality"):
            chg.append("quality %s → %s" % (prev["quality"], cur.get("quality")))
        if chg:
            px = ser[-1][1] if False else None
            lines.append("§0%s %s · %s" % ("4" if m == "XAU" else "5", metal_phrase(m, cur), " · ".join(chg)))
        s[m] = {"regime": cur.get("regime"), "regime_valid": cur.get("regime_valid"), "coint_ok": cur.get("coint_ok"),
                "zband": zb, "mband": mb, "quality": cur.get("quality"),
                "display_quality": disp_q, "gate_breaches": breaches,
                "z": None if z is None else round(z, 3),
                "date": ser[-1][0].isoformat() if ser else None}


# ═════════════════════════════════════════════════════════════════════════════
# §06 strike walls (CME options) — cadena COMPLETA, tarjeta por par en cada sesión nueva
# ═════════════════════════════════════════════════════════════════════════════
OPT_ROOT = {"EUR": "EUU", "JPY": "JPU", "GBP": "GBU", "AUD": "ADU", "CAD": "CAU", "CHF": "CHU"}
FUT_ROOT = {"EUR": "6E", "JPY": "6J", "GBP": "6B", "AUD": "6A", "CAD": "6C", "CHF": "6S"}
MIN_OI = 100                     # mismo filtro que build_options_summary.py
NEXT_MONTHLY_DTE = 7             # si el front vence en ≤7 días, enseña también el siguiente
TOP_N = 5


def user_lvl(ccy, x):
    return 1.0 / x if ccy in INV else x


def fk(ccy, k):
    return ("%.2f" if ccy == "JPY" else "%.4f") % k


def fkk(oi):
    return "%.1fk" % (oi / 1000.0)


def load_chain(session, ccy):
    """Lee los CSV canónicos de la sesión → (ref_future, {expiry: {strike_user: {c,p}}}).
    Convención del operador: USD/XXX invertidos (1/k) y call↔put intercambiados."""
    d = os.path.join(DATA, "options", "canonical", session)
    fp = os.path.join(d, FUT_ROOT[ccy] + ".csv")
    op = os.path.join(d, OPT_ROOT[ccy] + ".csv")
    if not (os.path.exists(fp) and os.path.exists(op)):
        return None, None
    with open(fp, encoding="utf-8", errors="ignore") as fh:
        futs = [r for r in csv.DictReader(fh) if r.get("type") == "FUT" and r.get("expiry", "") >= session
                and r.get("settle") not in (None, "")]
    if not futs:
        return None, None
    futs.sort(key=lambda r: r["expiry"])
    ref = user_lvl(ccy, float(futs[0]["settle"]))
    chains = {}
    with open(op, encoding="utf-8", errors="ignore") as fh:
        for r in csv.DictReader(fh):
            if r.get("type") != "OPT" or r.get("expiry", "") <= session:
                continue
            try:
                k = user_lvl(ccy, float(r["strike"]))
                oi = float(r.get("oi") or 0)
            except ValueError:
                continue
            side = (r.get("right") or "").upper()[:1]
            if ccy in INV:
                side = "P" if side == "C" else "C"          # un put CME = call del operador
            e = chains.setdefault(r["expiry"], {}).setdefault(k, {"c": 0.0, "p": 0.0})
            e["c" if side == "C" else "p"] += oi
    return ref, chains


def analyse_expiry(ccy, ref, chain):
    ch = {k: e for k, e in chain.items() if e["c"] + e["p"] >= MIN_OI}
    if not ch:
        return None
    tot = sorted(ch.items(), key=lambda kv: -(kv[1]["c"] + kv[1]["p"]))
    pin_k, pin = tot[0]
    above = {k: e for k, e in ch.items() if k > ref}
    below = {k: e for k, e in ch.items() if k < ref}
    cw = max(above.items(), key=lambda kv: kv[1]["c"]) if above else None
    pw = max(below.items(), key=lambda kv: kv[1]["p"]) if below else None
    near_k, near = min(ch.items(), key=lambda kv: abs(kv[0] - ref))
    return {"pin_k": pin_k, "pin_oi": pin["c"] + pin["p"],
            "call_k": cw[0] if cw else None, "call_oi": cw[1]["c"] if cw else None,
            "put_k": pw[0] if pw else None, "put_oi": pw[1]["p"] if pw else None,
            "near_k": near_k, "near_oi": near["c"] + near["p"], "near_pct": abs(near_k - ref) / ref,
            "oi_total": sum(e["c"] + e["p"] for e in ch.values()),
            "n_strikes": len(ch),
            "top": [(k, e["c"] + e["p"], e["c"], e["p"]) for k, e in tot[:TOP_N]]}


def pct_from(ref, k):
    return None if k is None else (k / ref - 1.0) * 100.0


def wall_block(ccy, ref, expiry, a, dte, gate, prev, oi_prev, label="front"):
    p = PAIR[ccy]
    out = ["🧱 <b>%s</b> · spot %s · %s vence %s (%d DTE) · OI %s · %d strikes · %s"
           % (p, fk(ccy, ref), label, expiry, dte, fkk(a["oi_total"]), a["n_strikes"], gate)]
    out.append("   pin        %s  %s  (%+.2f %%)" % (fk(ccy, a["pin_k"]), fkk(a["pin_oi"]), pct_from(ref, a["pin_k"])))
    out.append("   call wall  %s" % ("%s  %s calls  (%+.2f %%)" % (fk(ccy, a["call_k"]), fkk(a["call_oi"]), pct_from(ref, a["call_k"]))
                                    if a["call_k"] else "— (sin OI ≥100 por encima)"))
    out.append("   put wall   %s" % ("%s  %s puts  (%+.2f %%)" % (fk(ccy, a["put_k"]), fkk(a["put_oi"]), pct_from(ref, a["put_k"]))
                                    if a["put_k"] else "— (sin OI ≥100 por debajo)"))
    if a["call_k"] and a["put_k"]:
        out.append("   corredor   %s – %s  (%.2f %% de ancho)" % (fk(ccy, a["put_k"]), fk(ccy, a["call_k"]),
                                                                  (a["call_k"] / a["put_k"] - 1) * 100))
    out.append("   top OI     " + " · ".join("%s %s (c%s/p%s)" % (fk(ccy, k), fkk(t), fkk(c), fkk(pp)) for k, t, c, pp in a["top"]))
    flags = []
    if a["near_pct"] < WALL_NEAR_PCT:
        flags.append("⚠ spot a %.2f %% del strike %s (%s)" % (a["near_pct"] * 100, fk(ccy, a["near_k"]), fkk(a["near_oi"])))
    if dte <= 2:
        flags.append("⚠ vencimiento inminente — efecto pin máximo, mapa se reconstruye después")
    if prev:
        if prev.get("pin_k") is not None and abs(prev["pin_k"] - a["pin_k"]) > 1e-9:
            flags.append("pin migró %s → %s" % (fk(ccy, prev["pin_k"]), fk(ccy, a["pin_k"])))
        if prev.get("call_k") is not None and a["call_k"] is not None and abs(prev["call_k"] - a["call_k"]) > 1e-9:
            flags.append("call wall %s → %s" % (fk(ccy, prev["call_k"]), fk(ccy, a["call_k"])))
        if prev.get("put_k") is not None and a["put_k"] is not None and abs(prev["put_k"] - a["put_k"]) > 1e-9:
            flags.append("put wall %s → %s" % (fk(ccy, prev["put_k"]), fk(ccy, a["put_k"])))
    if oi_prev and a["oi_total"]:
        j = (a["oi_total"] - oi_prev) / oi_prev
        if abs(j) > OI_FRONT_JUMP:
            flags.append("OI %+.0f %% vs sesión anterior (%s)" % (j * 100, "dinero nuevo" if j > 0 else "cierre / roll"))
    if gate not in ("CLEAN",):
        flags.append("calidad %s — lectura de baja confianza" % gate)
    for f in flags:
        out.append("   " + f)
    return out


def check_walls(st, lines):
    s = st.setdefault("walls", {})
    js = read_json("OPTIONS_SURFACE.json")
    if not js:
        return
    sess = js.get("latest_session")
    if not sess or sess == s.get("session"):
        return
    gate0 = js.get("gate0") or {}
    sd = date.fromisoformat(sess)
    age_bd = bdays_between(sd, TODAY)
    head = "🧱 <b>§06 STRIKE WALLS · sesión %s</b>" % sess
    if age_bd > 4:
        head += " · ⚠ %d bd de antigüedad (Databento bloqueado / sin sesiones nuevas)" % age_bd
    blocks = [head, "(convención operador: USD/JPY, USD/CAD, USD/CHF ya invertidos; OI ≥ 100 contratos)"]
    prev_sess = s.get("session")
    for ccy in ["EUR", "JPY", "GBP", "AUD", "CAD", "CHF"]:
        gate = (gate0.get(ccy) or {}).get("verdict", "NA")
        ref, chains = load_chain(sess, ccy)
        if not chains:
            blocks.append("🧱 <b>%s</b> — sin cadena en la sesión (%s)" % (PAIR[ccy], gate))
            continue
        exps = sorted(chains)
        front = exps[0]
        a = analyse_expiry(ccy, ref, chains[front])
        if not a:
            blocks.append("🧱 <b>%s</b> — cadena vacía en %s" % (PAIR[ccy], front))
            continue
        dte = (date.fromisoformat(front) - sd).days
        prev = (s.get(ccy) or {}).get("front_metrics") if (s.get(ccy) or {}).get("front") == front else None
        oi_prev = (s.get(ccy) or {}).get("front_oi") if prev else None
        blocks.append("")
        blocks.extend(wall_block(ccy, ref, front, a, dte, gate, prev, oi_prev))
        rec = {"front": front, "front_metrics": {"pin_k": a["pin_k"], "call_k": a["call_k"], "put_k": a["put_k"]},
               "front_oi": a["oi_total"]}
        if dte <= NEXT_MONTHLY_DTE and len(exps) > 1:
            nxt = exps[1]
            b = analyse_expiry(ccy, ref, chains[nxt])
            if b:
                blocks.extend(wall_block(ccy, ref, nxt, b, (date.fromisoformat(nxt) - sd).days, gate, None, None, label="siguiente"))
        s[ccy] = rec
    s["session"] = sess
    lines.append(("WALLS", blocks))




# ═════════════════════════════════════════════════════════════════════════════
# COT · fuera de la página — solo cuando entra un reporte nuevo
# ═════════════════════════════════════════════════════════════════════════════
def check_cot(st, lines):
    s = st.setdefault("cot", {})
    js = read_json("pos_g8_cot.json")
    if not js:
        return
    rep = js.get("report_date")
    if not rep or rep == s.get("report"):
        return
    items = list(js.get("currencies") or [])
    for extra in ("usd", "metals"):
        v = js.get(extra)
        if isinstance(v, dict) and "ccy" in v:
            items.append(v)
        elif isinstance(v, dict):
            items.extend(x for x in v.values() if isinstance(x, dict) and "ccy" in x)
        elif isinstance(v, list):
            items.extend(x for x in v if isinstance(x, dict) and "ccy" in x)
    out = []
    for c in items:
        k = c.get("ccy")
        prev = (s.get("states") or {}).get(k)
        cur = c.get("state")
        tag = []
        if prev and prev != cur:
            tag.append("%s → %s" % (prev, cur))
        elif cur and cur != "NEUTRAL" and not prev:
            tag.append(cur)
        if c.get("divergence"):
            tag.append("divergencia LF/AM")
        if tag:
            out.append("  %s z %+.2f (%s) · %s" % (k, c.get("lf_z") or 0.0, cur, " · ".join(tag)))
        (s.setdefault("states", {}))[k] = cur
    if out:
        lines.append("COT · fuera de la página reporte %s" % rep)
        lines.extend(out)
    else:
        lines.append("COT · fuera de la página reporte %s · sin cambios de estado" % rep)
    s["report"] = rep


# ═════════════════════════════════════════════════════════════════════════════
# §07 Factor USD — v2.3 (ACTA_UF1): banda de dispersión · |z21| factor · libro
# ═════════════════════════════════════════════════════════════════════════════
def check_factor(st, lines):
    s = st.setdefault("factor", {})
    uf = read_json("USD_FACTOR.json")
    if not uf:
        return
    asof = uf.get("as_of")
    if not asof or asof == s.get("asof"):
        return
    out = []
    d = uf.get("dispersion") or {}
    band = d.get("band")
    one = (" (UN NOMBRE %s)" % d.get("one_name_ccy")) if d.get("one_name") else ""
    prev = s.get("band")
    if band and prev and band != prev:
        out.append("dispersión %s → %s%s · p%s" % (prev, band, one, d.get("D_pct")))
    elif band and not prev:
        out.append("dispersión %s%s · p%s" % (band, one, d.get("D_pct")))
    s["band"] = band
    z = (uf.get("factor") or {}).get("z21")
    zs = s.get("z_state", "in")
    if z is not None:
        if zs == "in" and abs(z) >= 2.0:
            out.append("factor USD 21 s. %+.2f %% · z %+.2f (cruza ±2)" % ((uf["factor"].get("cum21") or 0.0), z)); zs = "out"
        elif zs == "out" and abs(z) < 1.5:
            out.append("factor USD z21 vuelve a %+.2f" % z); zs = "in"
    s["z_state"] = zs
    br = read_json("BOOK_RISK.json") or {}
    bk = br.get("book") or {}
    if bk.get("status") in ("OK", "STALE"):
        r = bk.get("risk") or {}
        sh = r.get("share_on_basket")
        ss = s.get("share_state", "in")
        if sh is not None:
            if ss == "in" and sh > 0.80:
                out.append("libro: cuota sobre la cesta %.0f %% (> 80 %%) — VaR95 %.0f USD" % (sh * 100, r.get("var95_param") or 0)); ss = "out"
            elif ss == "out" and sh < 0.70:
                out.append("libro: cuota sobre la cesta vuelve a %.0f %%" % (sh * 100)); ss = "in"
        s["share_state"] = ss
        cola = bool(r.get("cola"))
        if cola != bool(s.get("cola")):
            out.append("libro: COLA %s (VaR param %.0f vs hist %.0f)" % ("ON" if cola else "OFF", r.get("var95_param") or 0, r.get("var95_hist") or 0))
        s["cola"] = cola
        if bk.get("status") == "STALE" and s.get("stale") != True:
            out.append("libro DESACTUALIZADO (snapshot %s)" % bk.get("snapshot_date"))
        s["stale"] = bk.get("status") == "STALE"
    for l in out:
        lines.append("§07 " + l)
    s["asof"] = asof


# ═════════════════════════════════════════════════════════════════════════════
# §01-b CTF — v2.4: s01b.py genera el EVENTO (log + events.jsonl); aquí solo el ENVÍO, con libro propio
#   de enviados (state["s01b"]["sent"]) → tres horarios de ejecución nunca repiten un encendido.
# ═════════════════════════════════════════════════════════════════════════════
def check_s01b(st, lines):
    s = st.setdefault("s01b", {"sent": []})
    j = read_json("S01B.json")
    if not j or not j.get("as_of"):
        return
    sent = set(s.get("sent") or [])
    pending = list(j.get("events") or [])
    ledger = os.path.join(DATA, "s01b", "events.jsonl")
    if os.path.exists(ledger):
        with open(ledger, encoding="utf-8") as fh:
            pending = [json.loads(line) for line in fh if line.strip()] + pending
    for ev in pending:
        key = "%s:%s:%s" % (ev.get("ccy"), ev.get("t"), ev.get("type"))
        if key in sent:
            continue
        c = (j.get("currencies") or {}).get(ev.get("ccy"), {})
        tag = "baseline · estado inicial, no encendido nuevo" if ev.get("baseline") else "ENCENDIDO"
        lines.append("§1b %s %s · estado %s — ΔTP22 %+.0f bp · θ %+.0f · ΔFX22 %+.2f %% · sesión %s · as-of %s · calidad %s — CTF: compatible con tensión fiscal · CONTEXT, sin voto"
                     % (ev.get("ccy"), tag, ev.get("signal", "ON"), ev.get("d_tp") or 0, ev.get("theta") or 0, ev.get("d_fx") or 0,
                        ev.get("t"), ev.get("acm_asof_t", ev.get("t")), " ".join(ev.get("flags", [])) or "OK"))
        sent.add(key)
    s["sent"] = sorted(sent)
    s["as_of"] = j.get("as_of")


# ═════════════════════════════════════════════════════════════════════════════
# Salud DQM — frescura contra el presupuesto del registry
# ═════════════════════════════════════════════════════════════════════════════
def _last_csv_date(path):
    """Última fecha (yyyymmdd) de un CSV del repo, sea OHLCV, Date,Value o NOM10/REAL10.
    v1.8: antes check_dqm solo leía CLOSE/Value y los RY_G8_* (NOM10) quedaban sin vigilar."""
    try:
        with open(path, encoding="utf-8", errors="ignore") as fh:
            rows = [l for l in fh if l.strip() and not l.startswith("#")]
        last = None
        for r in csv.DictReader(rows):
            d = (r.get("DATE") or r.get("Date") or r.get("date") or "").strip().replace("-", "")[:8]
            if len(d) == 8 and d.isdigit() and (last is None or d > last):
                last = d
        return last
    except Exception:
        return None


def check_dqm(st, lines):
    s = st.setdefault("dqm", {})
    if not os.path.exists(REGISTRY):
        note("DQM · sources/registry.csv ausente")
        return
    with open(REGISTRY, encoding="utf-8", errors="ignore") as fh:
        rows = [r for r in csv.DictReader(fh) if (r.get("primary_access") or "").startswith("data/")]
    for r in rows:
        fid, path = r["feed_id"], os.path.join(ROOT, r["primary_access"])
        try:
            budget = float(r.get("max_staleness_bd") or 0)
        except ValueError:
            budget = 0
        if not budget or not os.path.exists(path):
            continue
        last = None
        if path.endswith(".json"):
            js = read_json(os.path.relpath(path, DATA))
            if fid == "S01B" and js and js.get("status") == "PENDING_FIRST_SESSION":
                deadline = datetime.fromisoformat(js["pending_until"].replace("Z", "+00:00"))
                status = "PENDING" if datetime.now(timezone.utc) <= deadline else "DEAD"
                if status == "DEAD" and s.get(fid) != "DEAD":
                    lines.append("Salud S01B: primera sesión no publicada dentro del plazo previsto")
                s[fid] = status
                continue
            for key in (("as_of",) if fid in ("S01B", "USD_FACTOR") else ("latest_session", "report_date", "generated")):
                if js and js.get(key):
                    last = str(js[key])[:10].replace("-", "")
                    break
        else:
            last = _last_csv_date(path)          # v1.8: any CSV shape (DATE/Date, any value column)
        if not last or len(last) != 8:
            note("DQM · %s sin fecha legible" % fid)
            continue
        ld = date(int(last[:4]), int(last[4:6]), int(last[6:8]))
        bd = bdays_between(ld, TODAY)
        status = "DEAD" if bd > 2.5 * budget else "STALE" if bd > 1.5 * budget else "DEGRADED" if bd > budget else "LIVE"
        prev = s.get(fid)
        if prev and prev != status and (status in ("STALE", "DEAD") or prev in ("STALE", "DEAD")):
            lines.append("Salud %s: %s → %s (%d bd, presupuesto %.0f)" % (fid, prev, status, bd, budget))
        s[fid] = status


# ═════════════════════════════════════════════════════════════════════════════
# main
# ═════════════════════════════════════════════════════════════════════════════
def load_state():
    try:
        with open(STATE_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def _write_json(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def _write_public_and_private(public_path, doc):
    """El fichero público no lleva la clave walls. La copia completa va a private/ y daily_update la empuja solo a g8-macro-data."""
    private_path = os.path.join(os.path.dirname(public_path), "private", os.path.basename(public_path))
    _write_json(private_path, doc)
    public = dict(doc) if isinstance(doc, dict) else doc
    if isinstance(public, dict):
        public.pop("walls", None)
    _write_json(public_path, public)


def save_state(st):
    st["_updated_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    _write_public_and_private(STATE_PATH, st)


def summary_baseline(st):
    """Foto legible del estado actual (--baseline o primer arranque)."""
    out = ["<b>ESTADO ACTUAL DEL DASHBOARD</b>", ""]
    f = st.get("floors", {})
    if f:
        out.append("<b>§02 Floor spreads</b> (RFR − suelo, bp · AMPLE ≤2 · TIGHT 2–10 · PRESSURE >10)")
        for k, v in f.items():
            out.append("   %s  %s  %s%s" % (k, _floor_bp(v), v["badge"],
                                            "  · z extremo" if v.get("zband") else ""))
        out.append("")
    p = st.get("policy", {})
    if p:
        out.append("<b>§02 Policy rates</b>")
        out.append("   " + " · ".join("%s %.2f" % (k, v["v"]) for k, v in p.items()))
        out.append("")
    t = st.get("tp", {})
    if t:
        out.append("<b>§03 Term premium ACM 10Y</b> (TP · TP/NOM; ▲ = supera el umbral configurado 60 %, heurístico)")
        for k, v in t.items():
            out.append("   %s  TP %.2f %%  TP/NOM %s%s" % (k, v["tp"], "—" if v["ratio"] is None else "%.0f %%" % (v["ratio"] * 100),
                                                        "  ▲ >60 %" if v.get("fiscal") else ""))
        out.append("")
    u = st.get("vs_usd", {})
    if u:
        sj = read_json("S01B.json") or {}
        if sj.get("as_of"):
            out.append("<b>§01-b Lectura 22 s. · CTF</b> (CONTEXT, sin voto · ΔTP22 vs θ expanding p80 · ΔFX22 log · as-of %s%s)"
                       % (sj["as_of"], " · PROVISIONAL, sesión sin evaluar" if sj.get("provisional") else ""))
            for c, v in (sj.get("currencies") or {}).items():
                out.append("   %-4s ΔRNY %+5.0f ΔTP %+5.0f θ %5s ΔFX %6s  %s%s" % (
                    c, v.get("d_rny") or 0, v.get("d_tp") or 0, "·" if v.get("theta") is None else "%+.0f" % v["theta"],
                    "·" if v.get("d_fx") is None else "%+.2f%%" % v["d_fx"],
                    v.get("signal") if v.get("emitter") else "lectura", ("" if v.get("avail") == "OK" else " · " + v.get("avail"))))
            out.append("")
        out.append("<b>§01 Spread 10Y nominal vs USD</b> (+ = rinde más que USD)")
        for k, v in u.items():
            out.append("   %s−USD  %+.0f bp%s" % (k, v["spread_bp"], "  · z extremo" if v.get("zband") else ""))
        out.append("")
    ru = st.get("real_vs_usd", {})
    if ru:
        out.append("<b>§01 Spread 10Y REAL vs USD</b> (linkers · + = real más alto que USD)")
        for k, v in ru.items():
            out.append("   %s−USD  %+.0f bp  z %s%s" % (k, v["spread_bp"], "—" if v.get("z") is None else "%+.1f" % v["z"], "  · extremo" if v.get("zband") else ""))
        out.append("")
    m = st.get("metals", {})
    if m:
        out.append("<b>§04/§05 Metales MDP</b> (z vs ancla NFA · régimen)")
        for k, v in m.items():
            out.append("   %s  · quality %s" % (metal_phrase(k, v), v.get("quality")))
        out.append("")
    return out


def split_messages(parts, limit=3800):
    """parts: list[str] (líneas). Corta en mensajes ≤ limit respetando líneas."""
    msgs, cur = [], ""
    for ln in parts:
        add = ln + "\n"
        if len(cur) + len(add) > limit and cur:
            msgs.append(cur.rstrip())
            cur = ""
        cur += add
    if cur.strip():
        msgs.append(cur.rstrip())
    return msgs


# ═════════════════════════════════════════════════════════════════════════════
# brief.json — foto del estado para el §00 del dashboard (misma fuente que Telegram)
# ═════════════════════════════════════════════════════════════════════════════
BRIEF_PATH = os.path.join(DATA, "alerts", "brief.json")
MIN_TWIN_DATES = 3        # un veredicto FAILED con < 3 fechas-reporte es muestra insuficiente


def _last_date(name, col="CLOSE"):
    s = read_series(name, col=col)
    return s[-1][0].isoformat() if s else None



def _acm_nzd_is_synth():
    """True if ACM_G8_NZD.csv is the AUD-anchored proxy (QUALITY value contains SYNTH)."""
    p = os.path.join(DATA, "ACM_G8_NZD.csv")
    try:
        with open(p, encoding="utf-8", errors="ignore") as fh:
            rows = list(csv.DictReader(l for l in fh if l.strip() and not l.startswith("#")))
        return "SYNTH" in str((rows[-1] if rows else {}).get("QUALITY", "SYNTH")).upper()
    except OSError:
        return True


def _acm_quality(name):
    """Last QUALITY value of an ACM file ('' if the file has no such column)."""
    p = os.path.join(DATA, name)
    try:
        with open(p, encoding="utf-8", errors="ignore") as fh:
            rows = list(csv.DictReader(l for l in fh if l.strip() and not l.startswith("#")))
        return str((rows[-1] if rows else {}).get("QUALITY") or "")
    except OSError:
        return ""


def _acm_nzd_quality():
    p = os.path.join(DATA, "ACM_G8_NZD.csv")
    try:
        with open(p, encoding="utf-8", errors="ignore") as fh:
            rows = list(csv.DictReader(l for l in fh if l.strip() and not l.startswith("#")))
        return str((rows[-1] if rows else {}).get("QUALITY", ""))
    except OSError:
        return ""


def build_book(st):
    """Libro G8: una fila por divisa con lo que un operador lee en 8 segundos.
    Todo sale de ficheros del repo; flags declaran MANUAL/FROZEN/PROXY/NA."""
    rows = []
    js = read_json("pos_g8_cot.json") or {}
    cot = {c.get("ccy"): c for c in (js.get("currencies") or [])}
    man = read_json("manual/manual_inputs.json") or {}
    oj = read_json("OPTIONS_SURFACE.json") or {}
    gate0 = oj.get("gate0") or {}
    RFR = {"USD": "SOFR.csv", "EUR": "ESTR.csv", "GBP": "SONIA.csv", "JPY": "TONA.csv",
           "CAD": "CORRA.csv", "AUD": "AONIA.csv", "NZD": "NZD_OCR.csv", "CHF": "CH_POLICY.csv"}
    for c in ["USD", "EUR", "GBP", "JPY", "AUD", "NZD", "CAD", "CHF"]:
        r = {"ccy": c, "flags": []}
        # v1.6: NZD joins the generic RY path when RY_G8_NZD.csv exists and is fresh (NZ IIB linkers)
        nom = None
        if c != "CHF" and (c != "NZD" or os.path.exists(os.path.join(DATA, "RY_G8_NZD.csv"))):
            nom = read_series("RY_G8_%s.csv" % c, col="NOM10")
            if c == "NZD" and nom and bdays_between(nom[-1][0], TODAY) > 10:
                nom = None                                  # stale linker file → B2 nominal + BE const
        real = read_series("RY_G8_%s.csv" % c, col="REAL10") if nom else None
        be = read_series("RY_G8_%s.csv" % c, col="BE10") if nom else None
        if nom:
            r["nom"], r["real"], r["be"], r["nom_asof"] = nom[-1][1], (real[-1][1] if real else None), (be[-1][1] if be else None), nom[-1][0].isoformat()
            if c == "AUD":
                # acta P-8: nominal diario estimado (EST_AUD_V1) por delante del último dato RBA (semanal). Solo se muestra:
                # diferenciales vs USD, z y alertas siguen sobre datos oficiales (una estimación nunca dispara un aviso).
                est = [x for x in (read_series("AUD_NOWCAST.csv", col="NOM10") or []) if x[0] > nom[-1][0]]
                if est:
                    err = [x for x in (read_series("AUD_NOWCAST.csv", col="ERR10_BP") or []) if x[0] == est[-1][0]]
                    r["nom_rba"], r["nom_rba_asof"] = r["nom"], r["nom_asof"]
                    r["nom"], r["nom_asof"], r["nom_est"] = est[-1][1], est[-1][0].isoformat(), True
                    be_e = [x for x in (read_series("AUD_NOWCAST.csv", col="BE10") or []) if x[0] == est[-1][0]]
                    if be_e:                                        # V2: breakeven estimado; real = nominal − breakeven
                        r["be"], r["real"] = be_e[0][1], round(est[-1][1] - be_e[0][1], 4)
                    r["flags"].append("NOM/REAL/BE EST %s ±%s pb (curva F2 RBA %s; vs USD y alertas con RBA)" % (
                        est[-1][0].strftime("%d-%m"), ("%.0f" % err[0][1]) if err else "?", nom[-1][0].strftime("%d-%m")))
            if c == "NZD":
                r["flags"].append("REAL IIB (B2)")
        elif c == "NZD":
            b2 = read_series("NZD_BOND_10Y.csv", col="Value", datecol="Date")
            if b2 and bdays_between(b2[-1][0], TODAY) <= 7:
                r["nom"], r["real"], r["be"], r["nom_asof"] = b2[-1][1], None, None, b2[-1][0].isoformat()
                r["flags"].append("NOM B2 live")
            else:
                e = man.get("NZD_NOM_RBNZ") or {}
                r["nom"], r["real"], r["be"], r["nom_asof"] = e.get("value"), None, None, e.get("date")
                r["flags"].append("NOM MANUAL" + (" (B2 rancio)" if b2 else ""))
        else:
            # v1.7: CHF nominal 10Y = SNB spot (curve month-end + RSS daily), fetch local Mac
            chn = read_series("CHF_NOM_10Y.csv", col="Value", datecol="Date")
            if chn and bdays_between(chn[-1][0], TODAY) <= 7:
                r["nom"], r["real"], r["be"], r["nom_asof"] = chn[-1][1], None, None, chn[-1][0].isoformat()
                r["flags"].append("NOM SNB live")
            else:
                r["nom"] = r["real"] = r["be"] = None; r["nom_asof"] = None
                r["flags"].append("NOM NA (SNB)" + (" (rancio)" if chn else ""))
        if c == "CHF" and r.get("nom") is not None:
            # acta P-10: Suiza no emite bonos indexados → no hay breakeven de mercado. Con OK del propietario se muestra el
            # REAL ex post = nominal 10Y (SNB) − IPC a/a oficial (BFS, mensual); «be» lleva el IPC a/a, NO un breakeven.
            cpi = read_series("CHF_CPI_YOY.csv") or []
            if cpi and (TODAY.year - cpi[-1][0].year) * 12 + TODAY.month - cpi[-1][0].month <= 2:
                r["be"], r["real"] = cpi[-1][1], round(r["nom"] - cpi[-1][1], 4)
                r["flags"].append("REAL ex post (nom − IPC a/a BFS %s); BE = IPC a/a, no breakeven" % cpi[-1][0].strftime("%m/%Y"))
        # Quarterly survey/forecast constants are prohibited even if a legacy
        # manual file is restored with non-null values or disabled=False.
        if c in ("NZD", "CHF") and r.get("be") is None:
            r["flags"].append("BE/REAL no disponible: respaldo trimestral excluido")
        tp = read_series("ACM_G8_%s.csv" % c, col="TP10")
        if tp and ((c == "CHF" and not _acm_quality("ACM_G8_CHF.csv")) or (TODAY - tp[-1][0]).days > 35):
            # acta P-9: nada más viejo que mensual (ni el respaldo congelado CHF de 2025-07) → TP NO DISPONIBLE
            r["flags"].append("TP NO DISPONIBLE (último %s)" % tp[-1][0].isoformat())
            tp = None
        if tp:
            vals = [v for _, v in tp]
            r["tp"], r["tp_z"], r["tp_asof"] = vals[-1], zscore(vals), tp[-1][0].isoformat()
            if "FFILL" in _acm_quality("ACM_G8_%s.csv" % c).upper():
                # acta P-3: last ACM row built on a carried-forward tenor (AUD: weekly RBA F2)
                r["flags"].append("TP curva arrastrada (ffill)")
            if c == "CHF":
                # v1.7: real fit from acm_g8.py CHF carries a QUALITY column; the frozen 2025-07 file has none
                q = _acm_quality("ACM_G8_CHF.csv")
                if "NOWCAST" in q.upper():
                    r["flags"].append("TP ACM K=3 (nowcast 10Y)")
                else:
                    r["flags"].append("TP ACM K=3 (SNB curve)")
            if c == "NZD":
                # v1.6: real ACM (acm_g8.py NZD) has no QUALITY column; the proxy file tags SYNTH
                q = _acm_nzd_quality()
                r["flags"].append("TP SYNTH (AUD anchor)" if _acm_nzd_is_synth()
                                  else ("TP ACM K=3 short sample" if "SHORT" in q.upper() else "TP ACM K=3 (B2)"))
        else:
            r["tp"] = r["tp_z"] = r["tp_asof"] = None
            if c == "NZD":
                r["flags"].append("TP proxy no generado")
        t = (st.get("tp") or {}).get(c) or {}
        if t.get("fiscal"):
            r["flags"].append("TP/NOM ▲60%")
        rf = read_series(RFR[c])
        if c == "NZD":
            cash = read_series("NZD_CASH_ON.csv", col="Value", datecol="Date")
            if last_row_status("NZD_CASH_ON.csv") == "PROXY":
                r["flags"].append("RFR overnight PROXY (NZD_OCR); diferencial overnight−OCR = NA")
                # do not substitute the proxied cash series for the official overnight
            elif cash and bdays_between(cash[-1][0], TODAY) <= 7:
                rf = cash                                   # overnight interbank cash (B2)
            else:
                r["flags"].append("RFR = OCR (sin cash B2)")
        r["rfr"] = rf[-1][1] if rf else None
        if c == "AUD" and rf:
            # AONIA se publica T+1: si la política oficial ya cambió (AU_POLICY), se avisa sin sustituir el dato.
            pol = read_series("AU_POLICY.csv")
            if pol and pol[-1][0] > rf[-1][0] and abs(pol[-1][1] - rf[-1][1]) > 1e-9:
                # Fecha de la decisión (announced_date) desde el Acta P-1; si no se encuentra, se omite.
                _dec = ""
                try:
                    for _ln in open(os.path.join(ROOT, "data", "manual", "policy_decisions.csv"), encoding="utf-8"):
                        _p = _ln.strip().split(",")
                        if len(_p) > 3 and _p[0] == "AU" and _p[1] == pol[-1][0].strftime("%Y-%m-%d"):
                            _dec = "decisión %s; " % datetime.strptime(_p[3], "%Y-%m-%d").strftime("%d-%m")
                except Exception:
                    _dec = ""
                r["flags"].append("RFR AONIA %s; cash rate %.2f (%sdesde %s; AONIA T+1; RBA MR 2026-30 rba.gov.au)" % (
                    rf[-1][0].strftime("%d-%m"), pol[-1][1], _dec, pol[-1][0].strftime("%d-%m")))
        if c == "CHF":
            sar = read_series("CHF_SARON.csv", col="Value", datecol="Date")
            if sar and bdays_between(sar[-1][0], TODAY) <= 7:
                rf = sar
                r["rfr"] = sar[-1][1]
            else:
                r["flags"].append("RFR = policy (SARON proxy)")
        f = (st.get("floors") or {}).get(c) or {}
        r["floor_bp"], r["floor_badge"] = f.get("last"), f.get("badge")
        u = (st.get("vs_usd") or {}).get(c) or {}
        r["vs_usd_bp"] = u.get("spread_bp")
        ru = (st.get("real_vs_usd") or {}).get(c) or {}          # v1.9
        r["real_vs_usd_bp"] = ru.get("spread_bp")
        r["real_vs_usd_z"] = ru.get("z")
        if ru.get("zband"):
            r["flags"].append("REAL vs USD z %s" % ("techo" if ru["zband"] == "HI" else "suelo"))
        if u.get("zband"):
            r["flags"].append("vs USD z %s" % ("techo" if u["zband"] == "HI" else "suelo"))
        k = cot.get(c) or (js.get("usd") if c == "USD" and isinstance(js.get("usd"), dict) else None) or {}
        r["lf_z"], r["cot_state"] = k.get("lf_z"), k.get("state")
        if k.get("proxy"):
            r["flags"].append("COT proxy (−mean LF z)")
        if k.get("divergence"):
            r["flags"].append("COT DIV LF/AM")
        if c in PAIR:
            g = (gate0.get(c) or {}).get("verdict")
            if g and g != "CLEAN":
                r["flags"].append("walls %s" % g)
        rows.append(r)
    return rows

def surface_snapshot(oj, ccy):
    """v1.6: la fila de §06 para el brief — MISMOS datos (OPTIONS_SURFACE.json latest[ccy])
    y MISMA convención de usuario que §06: en JPY/CAD/CHF el nivel es 1/k y call↔put
    se intercambian. Devuelve strikes C/P (OI≥100), front OI (+Δ1D) y top-3 walls."""
    d = (oj.get("latest") or {}).get(ccy) or {}
    if not d:
        return {}
    inv = ccy in INV
    prev = (oj.get("prev") or {}).get(ccy) or {}
    out = {"front": d.get("front"),
           "strikes_c": d.get("n_put") if inv else d.get("n_call"),
           "strikes_p": d.get("n_call") if inv else d.get("n_put"),
           "front_oi": d.get("oi_front"),
           "front_oi_d1": (d["oi_front"] - prev["oi_front"]) if (d.get("oi_front") is not None and prev.get("oi_front") is not None) else None,
           "top": []}
    for x in (d.get("walls") or [])[:3]:
        try:
            k = float(x["k"])
            lvl = (1.0 / k) if inv else k
            c, p = (x.get("p"), x.get("c")) if inv else (x.get("c"), x.get("p"))
            out["top"].append({"level": round(lvl, 2 if ccy == "JPY" else 4), "oi": x.get("oi"), "c": c, "p": p})
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            continue
    return out


def build_brief(st, wall_lines):
    b = {"generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
         "section_numbering": "00-07",
         "doctrine": "Contexto de composición. La dirección nace en el embudo 7+1 (TradingView); "
                     "el dashboard informa, no decide. Ninguna línea es una señal de entrada.",
         "as_of": {}, "gates": {}, "bullets": [], "dqm": [], "walls": []}
    # as-of por capa
    rates = [d for d in (_last_date("RY_G8_%s.csv" % c, "NOM10") for c in ("USD", "EUR", "GBP", "JPY", "CAD", "AUD")) if d]
    b["as_of"]["rates"] = max(rates) if rates else None
    # La fecha más nueva tapaba la pata más vieja (24-dic: «rates 24» con GBP del 17). Se publica también la más
    # antigua y la fecha de cada divisa; «rates» no cambia de significado para no romper lectores.
    by_ccy = {c: _last_date("RY_G8_%s.csv" % c, "NOM10") for c in ("USD", "EUR", "GBP", "JPY", "CAD", "AUD", "NZD")}
    by_ccy = {c: d for c, d in by_ccy.items() if d}
    if by_ccy:
        oldest = min(by_ccy.values())
        b["as_of"]["rates_oldest"] = oldest
        b["as_of"]["rates_oldest_ccy"] = [c for c, d in by_ccy.items() if d == oldest]
        b["as_of"]["rates_by_ccy"] = by_ccy
    js = read_json("pos_g8_cot.json") or {}
    b["as_of"]["cot"] = js.get("report_date")
    oj = read_json("OPTIONS_SURFACE.json") or {}
    b["as_of"]["options"] = oj.get("latest_session")
    mx = read_series("MFV_G8_XAU.csv", col="MDP_Z")
    b["as_of"]["metals"] = mx[-1][0].isoformat() if mx else None
    # gates
    tw = read_json("twin/pos_g8_twin.json") or {}
    dates = 0
    try:
        hist = read_series("twin/pos_g8_py_history.csv", col="lf_z") or []
        dates = len(set(d for d, _ in hist))
    except Exception:
        pass
    status = tw.get("status")
    if status == "FAILED" and (tw.get("compared_from") == tw.get("compared_to") or dates < MIN_TWIN_DATES):
        label = "POS twin-test: muestra insuficiente (%s barras, 1 fecha) — no es un FAILED válido; refrescar export Pine" % tw.get("bars_compared")
        status = "INSUFFICIENT"
    else:
        label = "POS twin-test: %s (%s barras, %.1f sem)" % (status, tw.get("bars_compared"), tw.get("weeks_elapsed") or 0)
    b["gates"]["pos_twin"] = {"status": status, "label": label, "bars": tw.get("bars_compared"),
                              "from": tw.get("compared_from"), "to": tw.get("compared_to")}
    # bullets: estado actual (extremos), no cambios
    f = st.get("floors", {})
    fl = ["%s %s %s%s" % (k, _floor_bp(v), v["badge"], " (z extremo)" if v.get("zband") else "") for k, v in f.items() if v["badge"] != "AMPLE" or v.get("zband")]
    b["bullets"].append({"sec": "§02 Floor spreads", "text": " · ".join(fl) if fl else "todos AMPLE — sin presión de reservas"})
    t = st.get("tp", {})
    tl = ["%s TP %.2f %% (TP/NOM %.0f %% ▲60)" % (k, v["tp"], (v["ratio"] or 0) * 100) for k, v in t.items() if v.get("fiscal")]
    tl += ["%s ΔTP 1d extremo" % k for k, v in t.items() if v.get("band") == "EXT"]
    b["bullets"].append({"sec": "§03 Term premium", "text": " · ".join(tl) if tl else "TP/NOM bajo el umbral configurado (60 %, heurístico) y sin salto diario extremo"})
    u = st.get("vs_usd", {})
    ul = ["%s−USD %+.0f bp (z %s)" % (k, v["spread_bp"], "techo" if v["zband"] == "HI" else "suelo") for k, v in u.items() if v.get("zband")]
    ul += ["%s Δ1w extremo" % k for k, v in u.items() if v.get("mband") == "EXT"]
    b["bullets"].append({"sec": "§01 Spread 10Y vs USD", "text": " · ".join(ul) if ul else "ningún diferencial en extremo de su año"})
    ru = st.get("real_vs_usd", {})
    rl = ["%s−USD real %+.0f bp (z %s)" % (k, v["spread_bp"], "techo" if v["zband"] == "HI" else "suelo") for k, v in ru.items() if v.get("zband")]
    rl += ["%s real Δ1w extremo" % k for k, v in ru.items() if v.get("mband") == "EXT"]
    b["bullets"].append({"sec": "§01 REAL 10Y vs USD", "text": " · ".join(rl) if rl else "ningún diferencial real en extremo de su año"})
    m = st.get("metals", {})
    ml = ["%s%s%s" % (metal_phrase(k, v), " (|z|≥2)" if v.get("zband") else "",
                      " [REVIEW]" if (v.get("display_quality") or v.get("quality")) == "REVIEW" else "")
          for k, v in m.items()]
    b["bullets"].append({"sec": "§04/§05 Metales MDP", "text": (" · ".join(ml) if ml else "sin dato") + " — valoración, no timing"})
    cl = []
    for c in (js.get("currencies") or []):
        if c.get("state") and c["state"] != "NEUTRAL":
            cl.append("%s %s (LF z %+.2f)" % (c["ccy"], c["state"], c.get("lf_z") or 0))
        elif c.get("divergence"):
            cl.append("%s divergencia LF/AM" % c["ccy"])
    b["bullets"].append({"sec": "COT · fuera de la página", "text": " · ".join(cl) if cl else "sin crowding — todo NEUTRAL"})
    # v2.4 §01-b — lectura 22 s. y CTF (CONTEXT, sin voto)
    try:
        sj = read_json("S01B.json") or {}
        if sj.get("as_of"):
            cur = sj.get("currencies") or {}
            on = [c for c, v in cur.items() if v.get("signal") == "ON"]
            na = [c for c, v in cur.items() if v.get("avail") not in ("OK",) and v.get("emitter")]
            t = "CTF ON: %s" % (", ".join(on) if on else "ninguna")
            if sj.get("provisional"):                                   # E2: vista previa de mediodía, estado del último --final
                t += " (PROVISIONAL)"
            t += " · ΔTP22 " + " ".join("%s %+.0f" % (c, (v.get("d_tp") or 0)) for c, v in cur.items() if v.get("d_tp") is not None)
            if na:
                t += " · sin evaluar: " + ", ".join("%s(%s)" % (c, cur[c].get("avail")) for c in na)
            b["as_of"]["s01b"] = sj.get("as_of")
            b["bullets"].append({"sec": "§01-b CTF", "text": t})
    except Exception as e:
        note("s01b: %s" % e)
    # v2.3 §07 factor USD — contexto de composición, nunca dirección
    try:
        uf = read_json("USD_FACTOR.json") or {}
        if uf.get("as_of"):
            f = uf.get("factor") or {}; d = uf.get("dispersion") or {}; p = uf.get("pca") or {}
            t = "f USD 21 s. %+.2f %% (z %+.2f) · dispersión %s%s · S %.0f %%" % (
                f.get("cum21") or 0.0, f.get("z21") or 0.0, dispersion_phrase(d),
                (" · UN NOMBRE " + str(d.get("one_name_ccy"))) if d.get("one_name") else "",
                (p.get("S_pc1") or 0.0) * 100)
            br = read_json("BOOK_RISK.json") or {}
            bk = br.get("book") or {}
            if bk.get("status") in ("OK", "STALE"):
                r = bk.get("risk") or {}
                t += " · libro VaR95 %.0f USD · cuota cesta %.0f %%%s" % (r.get("var95_param") or 0, (r.get("share_on_basket") or 0) * 100,
                                                                  " · COLA" if r.get("cola") else "")
            b["as_of"]["factor"] = uf.get("as_of")
            b["bullets"].append({"sec": "§07 Factor USD", "text": t})
    except Exception as e:
        note("factor: %s" % e)
    # walls: foto por par de la sesión vigente (pin / call / put / proximidad), siempre
    sess = oj.get("latest_session")
    if sess:
        gate0 = oj.get("gate0") or {}
        sd = date.fromisoformat(sess)
        for ccy in ["EUR", "JPY", "GBP", "AUD", "CAD", "CHF"]:
            try:
                ref, chains = load_chain(sess, ccy)
                if not chains:
                    b["walls"].append({"pair": PAIR[ccy], "note": "sin cadena"}); continue
                exps = sorted(chains)
                front = exps[0]
                dte = (date.fromisoformat(front) - sd).days
                use = front
                if dte <= NEXT_MONTHLY_DTE and len(exps) > 1:
                    use = exps[1]                 # mapa operable = siguiente mensual
                a = analyse_expiry(ccy, ref, chains[use])
                if not a:
                    b["walls"].append({"pair": PAIR[ccy], "note": "cadena vacía"}); continue
                w = {"pair": PAIR[ccy], "spot": round(ref, 5), "expiry": use,
                     "pin": round(a["pin_k"], 5), "call": None if a["call_k"] is None else round(a["call_k"], 5),
                     "put": None if a["put_k"] is None else round(a["put_k"], 5),
                     "near_pct": round(a["near_pct"] * 100, 2), "near_k": round(a["near_k"], 5),
                     "gate0": (gate0.get(ccy) or {}).get("verdict", "NA")}
                w.update(surface_snapshot(oj, ccy))      # v1.6: §06 row (strikes C/P, front OI, top-3 walls)
                b["walls"].append(w)
            except Exception as e:
                b["walls"].append({"pair": PAIR[ccy], "note": "error %s" % e})
    try:
        b["book"] = build_book(st)
    except Exception as e:
        b["book"] = []; note("book: %s" % e)
    # dqm
    for fid, s in (st.get("dqm") or {}).items():
        if s in ("STALE", "DEAD"):
            b["dqm"].append({"feed": fid, "status": s})
    for ccy, s in (st.get("policy_coherence") or {}).items():       # Acta P-1
        if s.get("status") == "SUSPECT":
            b["dqm"].append({"feed": "POLICY_" + ccy, "status": "SUSPECT", "gap_bp": s.get("gap_bp")})
    if NOTES:
        b["notes"] = NOTES[:8]
    try:
        tools_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools")
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        import agent_doctor as _ad
        _diag = _ad.collect_diagnosis()
        b["doctor_summary"] = {
            "priority_counts": _diag.get("priority_counts") or {},
            "incidents_count": len(_diag.get("incidents") or []),
            "telegram_summary": _ad.format_telegram_summary(_diag),
        }
    except Exception:
        pass
    _write_public_and_private(BRIEF_PATH, b)


def main(argv):
    dry = "--dry-run" in argv
    baseline = "--baseline" in argv
    st = load_state()
    s01b_before = copy.deepcopy(st.get("s01b", {"sent": []}))
    delivery_ok = True
    first = not st
    lines = []
    for fn in (check_floors, check_policy, check_tp, check_vs_usd, check_real_vs_usd, check_s01b, check_metals, check_walls, check_cot, check_factor, check_dqm, check_policy_coherence):
        try:
            fn(st, lines)
        except Exception as e:                         # Ley 2: ruidoso, nunca corrompe
            if fn.__name__ == "check_walls":
                note("ERROR opciones")
            else:
                note("ERROR %s: %s" % (fn.__name__, e))
    if first and not baseline:
        baseline = True                                # primer arranque = baseline automático

    walls = [b for b in lines if isinstance(b, tuple) and b[0] == "WALLS"]
    events = [l for l in lines if isinstance(l, str)]
    head = "<b>G8 MACRO · %s</b>" % TODAY.isoformat()
    body = [head]
    if baseline:
        body.append("🟢 dashboard_alerts v1.1 — baseline fijado (a partir de ahora solo cambios)")
        body.append("")
        body.extend(summary_baseline(st))
    elif events:
        body.append("<b>CAMBIOS DETECTADOS</b>")
        body.append("")
        sec_names = {"§01": "§01 Spread vs USD", "§1b": "§01-b Lectura 22 s. · CTF (CONTEXT)",
                     "§02": "§02 Floor spreads · tipos oficiales", "§03": "§03 Term premium",
                     "§04": "§04 Oro", "§05": "§05 Plata", "§06": "§06 Opciones", "§07": "§07 Factor USD"}
        last_sec = None
        for l in events:
            sec = l[:3]
            if sec in sec_names and sec != last_sec:
                if last_sec is not None:
                    body.append("")
                body.append("<b>%s</b>" % sec_names[sec])
                last_sec = sec
            body.append(("   " + l[4:].strip()) if sec in sec_names else l)
    if len(body) > 1:
        try:
            tools_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools")
            if tools_dir not in sys.path:
                sys.path.insert(0, tools_dir)
            import agent_doctor as _ad
            _diag = _ad.collect_diagnosis()
            summary = _ad.format_telegram_summary(_diag)
            if _log_ok(summary):
                body.append("")
                body.append(summary)
        except Exception:
            pass
    if NOTES:
        safe = [n for n in NOTES[:6] if _log_ok(n)]
        body.append("")
        body.append("DQM: " + " | ".join(safe) if safe else "DQM: avisos omitidos del log")

    alert_msgs = []
    if len(body) > 1:
        alert_msgs.extend(split_messages(body))
    wall_msgs = []
    for _, blocks in walls:
        wall_msgs.extend(split_messages(blocks))
    if not alert_msgs and not wall_msgs:
        print("dashboard_alerts: sin cambios — nada que enviar")
    else:
        n = len(alert_msgs)
        for i, m in enumerate(alert_msgs):
            tag = "" if n == 1 else " (%d/%d)" % (i + 1, n)
            text = m if i == 0 else "<b>G8 MACRO · %s</b>%s\n" % (TODAY.isoformat(), tag) + m
            if _log_ok(text):
                print(text)
                print("-" * 60)
            else:
                print("dashboard_alerts: aviso omitido del log")
            if not dry:
                delivery_ok = tg_send(text) is True and delivery_ok
        if wall_msgs and dry:
            print("dashboard_alerts: avisos de opciones omitidos del log")
        elif wall_msgs:
            for m in wall_msgs:
                delivery_ok = tg_send(m) is True and delivery_ok
    if not dry:
        if not delivery_ok:
            st["s01b"] = s01b_before
        try:
            wl = [l for _, blocks in walls for l in blocks]
            build_brief(st, wl)
        except Exception as e:
            print("brief: error %s" % type(e).__name__)
        save_state(st)
    return 0 if dry or delivery_ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
