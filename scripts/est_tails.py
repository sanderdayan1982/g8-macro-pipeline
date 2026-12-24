#!/usr/bin/env python3
"""
est_tails.py — lote 2 (24-dic-2026): cola diaria ESTIMADA de GBP (2Y, 10Y, breakeven, real, TP, RNY) y AUD (TP, RNY).

Por qué: el BoE para sus curvas unos días (Navidad) o deja de publicar un solo punto (6M), y la RBA publica F2 una vez por
semana. Entre publicaciones §01 y §01-b se quedaban congelados. Modelo: sources/nowcast_tails.json (aquí no hay parámetros).

    nivel(d) = último dato oficial + Σ β·Δdrivers          β por MCO sin constante, drivers oficiales y públicos
    TP10/RNY10(d) = último ACM oficial + Σ k·Δcurva        k = mapa lineal del propio fichero ACM_G8_<CCY>.csv publicado

Reglas: (1) nunca escribe en un fichero oficial ni en ACM; (2) si un tramo es oficial ese día se usa el oficial y solo se
estima lo que falta; (3) un día sin ningún driver del mismo día no se estima; (4) el dato oficial sustituye a la estimación;
(5) la señal de §01-b no lee estos ficheros: solo los pinta la página, en ámbar y con su error.

Salidas: data/est/EST_TAIL_GBP.csv, EST_TAIL_AUD.csv (historial que solo crece: lo ya superado por el dato oficial queda como
registro para medir el error real), data/est/EST_TAILS.json (estado, bases, error, ventana de 22 sesiones para §01-b y
marcador) y data/est/EST_LOG.csv (est_track.py: cada estimación tal como se publicó, para compararla con el dato oficial).
rc 0 = al día; 1 = falta algún insumo (se publica lo válido).
"""
import bisect
import csv
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import est_track as TRACK  # noqa: E402
from aud_nowcast import parse_date, read_series  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join("sources", "nowcast_tails.json")
HEADER = ["DATE", "NOM2Y", "NOM10Y", "BE10", "REAL10", "Y10_FIT", "RNY10", "TP10", "H_BD", "ERR2Y_BP", "ERR10_BP", "ERRBE_BP",
          "ERRREAL_BP", "ERRRNY_BP", "ERRTP_BP", "BASE_DATE", "BASE_ACM", "MODEL"]
OUT_JSON = os.path.join("data", "est", "EST_TAILS.json")
WINDOW, KEEP_SESSIONS, MAX_LAG_BD = 22, 10, 3      # misma ventana y tolerancia que s01b.py


class Ser(object):
    """Serie diaria con búsqueda rápida."""

    def __init__(self, pts):
        self.pts = pts
        self.d = [p[0] for p in pts]
        self.v = [p[1] for p in pts]
        self.map = dict(pts)

    def asof(self, d, strict=False):
        i = bisect.bisect_left(self.d, d) if strict else bisect.bisect_right(self.d, d)
        return self.v[i - 1] if i else None


def cut(pts, upto):
    return [p for p in pts if upto is None or p[0] <= upto]


def dx(drv, names, d0, d1):
    out = []
    for n in names:
        s, lag = drv[n]
        a, b = s.asof(d0, bool(lag)), s.asof(d1, bool(lag))
        if a is None or b is None:
            return None
        out.append(b - a)
    return out


def fit(target, drv, names, years, min_obs):
    """→ (beta, {d1: residuo}) sobre variaciones entre fechas consecutivas del objetivo, o None."""
    if len(target.pts) < 2:
        return None
    start = target.d[-1] - timedelta(days=int(365.25 * years))
    k = bisect.bisect_left(target.d, start)
    X, y, dd = [], [], []
    for i in range(k + 1, len(target.d)):
        r = dx(drv, names, target.d[i - 1], target.d[i])
        if r is not None:
            X.append(r)
            y.append(target.v[i] - target.v[i - 1])
            dd.append(target.d[i])
    if len(y) < min_obs:
        return None
    X, y = np.array(X), np.array(y)
    b, *_ = np.linalg.lstsq(X, y, rcond=None)
    return b, dict(zip(dd, y - X @ b))


def rms_h(res, h):
    """Error de la SUMA de h residuos consecutivos, en pb."""
    v = np.array(res)
    if h <= 0 or len(v) <= h:
        return 0.0 if h <= 0 else float("nan")
    return float(np.sqrt(np.mean(np.convolve(v, np.ones(h), mode="valid") ** 2)) * 100)


def grid(drv, names, base, upto=None):
    """Fechas posteriores a `base` en las que algún driver del mismo día tiene observación."""
    ds = set()
    for n in names:
        s, lag = drv[n]
        if not lag:
            ds.update(d for d in s.d[bisect.bisect_right(s.d, base):] if d.weekday() < 5 and (upto is None or d <= upto))
    return sorted(ds)


def walk(target, drv, names, cfg, dates):
    """{d: (nivel, h)} y residuos del modelo completo. Cada día usa los drivers que existen ESE día."""
    full = fit(target, drv, names, cfg["calibration_years"], cfg["min_obs"])
    if full is None:
        return {}, None
    cache, out = {tuple(names): full}, {}
    level, prev, h = target.v[-1], target.d[-1], 0
    for d in dates:
        use = tuple(n for n in names if drv[n][1] or d in drv[n][0].map)
        if all(drv[n][1] for n in use):
            continue
        if use not in cache:
            cache[use] = fit(target, drv, list(use), cfg["calibration_years"], cfg["min_obs"])
        f, r = cache[use], dx(drv, use, prev, d)
        if f is None or r is None:
            break
        h += 1
        if h > cfg["max_horizon_bd"]:
            break
        level += float(np.dot(f[0], r))
        out[d], prev = (level, h), d
    return out, full


def load(root, cfg, upto=None):
    data = os.path.join(root, "data")
    drv = {n: (Ser(cut(read_series(os.path.join(data, c["file"]), c["col"]), upto)), int(c["lag_bd"])) for n, c in cfg["drivers"].items()}
    acm = {c: {k: Ser(read_series(os.path.join(data, "ACM_G8_%s.csv" % c), k)) for k in ("Y10_FIT", "RNY10", "TP10")} for c in ("GBP", "AUD")}
    legs = {c: {n: Ser(read_series(os.path.join(data, l["file"]), l["col"])) for n, l in cfg[c]["legs"].items()} for c in ("GBP", "AUD")}
    return drv, acm, legs


def estimate_gbp(cfg, drv, acm, legs):
    """→ (filas, meta). Tramos oficiales tal cual; 6M ausente reconstruido con 1Y y 2Y oficiales; el resto, con drivers."""
    c, L = cfg["GBP"], legs["GBP"]
    order = ["Y05", "Y1", "Y2", "Y5", "Y10"]
    if any(not L[n].d for n in L) or any(not s.d for s, _ in drv.values()) or not acm["TP10"].d:
        return {}, {"status": "INPUT_MISSING"}
    base = min(L[n].d[-1] for n in ("Y1", "Y2", "Y5", "Y10"))          # curva oficial sin el 6M
    full = [d for d in acm["TP10"].d if all(d in L[n].map for n in order)]      # sin filas ACM con la curva arrastrada
    if not full:
        return {}, {"status": "INPUT_MISSING"}
    base_acm = full[-1]
    names = sorted({n for l in c["legs"].values() for n in l["drivers"]})
    dates = grid(drv, names, base)
    path, fits = {}, {}
    for n in ("Y1", "Y2", "Y5", "Y10", "BE"):
        t = Ser(cut(L[n].pts, base))
        path[n], fits[n] = walk(t, drv, c["legs"][n]["drivers"], cfg, dates)
        if fits[n] is None:
            return {}, {"status": "CALIBRATION_FAILED"}
    # 6M: hueco cubierto con 1Y/2Y oficiales; desde `base`, con sus propios drivers
    gap = {"GB_1Y": (L["Y1"], 0), "GB_2Y": (L["Y2"], 0)}
    y05, gap_dates = L["Y05"], []
    fg = fit(y05, gap, c["gap_6m"], cfg["calibration_years"], cfg["min_obs"])
    fd = fit(y05, drv, c["legs"]["Y05"]["drivers"], cfg["calibration_years"], cfg["min_obs"])
    if fg is None or fd is None:
        return {}, {"status": "CALIBRATION_FAILED"}
    pts = list(y05.pts)
    for d in L["Y1"].d[bisect.bisect_right(L["Y1"].d, y05.d[-1]):]:
        if d > base or d not in L["Y2"].map:
            continue
        r = dx(gap, c["gap_6m"], pts[-1][0], d)
        pts.append((d, pts[-1][1] + float(np.dot(fg[0], r))))
        gap_dates.append(d)
    ser05 = Ser([p for p in pts if p[0] <= base])
    # walk() calibra con la serie que recibe: se le pasa la oficial prolongada solo para arrancar en `base`
    lvl, prev, h, p05 = ser05.v[-1], base, 0, {}
    for d in dates:
        use = [n for n in c["legs"]["Y05"]["drivers"] if drv[n][1] or d in drv[n][0].map]
        f = fit(y05, drv, use, cfg["calibration_years"], cfg["min_obs"]) if len(use) < len(c["legs"]["Y05"]["drivers"]) else fd
        if all(drv[n][1] for n in use) or h >= cfg["max_horizon_bd"]:
            continue
        lvl += float(np.dot(f[0], dx(drv, use, prev, d)))
        h, prev = h + 1, d
        p05[d] = (lvl, h)
    path["Y05"], fits["Y05"] = p05, fd
    # mapa lineal exacto curva → ACM, leído del fichero publicado
    com = full
    if len(com) < cfg["min_obs"]:
        return {}, {"status": "CALIBRATION_FAILED"}
    A = np.array([[1.0] + [L[n].map[d] for n in order] for d in com])
    K, worst = {}, 0.0
    for k in ("Y10_FIT", "RNY10", "TP10"):
        y = np.array([acm[k].map[d] for d in com])
        K[k], *_ = np.linalg.lstsq(A, y, rcond=None)
        worst = max(worst, float(np.abs(y - A @ K[k]).max()) * 100)
    if worst > 0.5:                                                     # pb: si deja de ser exacto, no se extrapola
        return {}, {"status": "MAP_NOT_EXACT", "map_worst_bp": round(worst, 2)}
    level = lambda n, d: ser05.map.get(d) if n == "Y05" and d <= base else L[n].map.get(d) if d <= base else path[n].get(d, (None,))[0]
    legs_res = {n: fits[n][1] for n in order}
    common = sorted(set.intersection(*[set(r) for r in legs_res.values()]))
    rows = {}
    for d in [x for x in L["Y10"].d if base_acm < x <= base] + dates:
        cur = [level(n, d) for n in order]
        if any(x is None for x in cur):
            continue
        h = 0 if d <= base else path["Y10"][d][1]
        hg = len([x for x in gap_dates if x <= min(d, base)])
        row = {"DATE": d, "H_BD": h, "BASE_DATE": base, "BASE_ACM": base_acm}
        for k in K:
            row[k] = float(K[k][0] + np.dot(K[k][1:], cur))
            eg = abs(K[k][1]) * rms_h(list(fg[1].values()), hg)
            ed = rms_h([sum(K[k][1 + i] * legs_res[n][x] for i, n in enumerate(order)) for x in common], h)
            row["ERR_" + k] = math.hypot(eg, ed)
        if h:
            row.update(NOM2Y=path["Y2"][d][0], NOM10=path["Y10"][d][0], BE10=path["BE"][d][0])
            row["REAL10"] = row["NOM10"] - row["BE10"]
            both = sorted(set(fits["Y10"][1]) & set(fits["BE"][1]))
            row.update(ERR2Y=rms_h(list(fits["Y2"][1].values()), h), ERR10=rms_h(list(fits["Y10"][1].values()), h),
                       ERRBE=rms_h(list(fits["BE"][1].values()), h), ERRREAL=rms_h([fits["Y10"][1][x] - fits["BE"][1][x] for x in both], h))
        rows[d] = row
    return rows, {"status": "OK", "base_curve": base.isoformat(), "base_acm": base_acm.isoformat(), "map_worst_bp": round(worst, 3),
                  "six_month_rebuilt": [x.isoformat() for x in gap_dates]}


def estimate_aud(cfg, drv, acm, legs, nowcast):
    """TP/RNY: Δ = k·Δ(3M, 6M, 2Y, 10Y). Letras oficiales; 2Y/10Y del nowcast P-8. `nowcast` = {col: {fecha: (nivel, err_pb)}}."""
    L = legs["AUD"]
    names = ["B3", "B6", "Y2", "Y10"]
    if any(not L[n].d for n in names) or not acm["TP10"].d:
        return {}, {"status": "INPUT_MISSING"}
    full = [d for d in acm["TP10"].d if all(d in L[n].map for n in names)]     # sin filas ACM con la curva arrastrada
    if not full:
        return {}, {"status": "INPUT_MISSING"}
    base = full[-1]
    start = base - timedelta(days=int(365.25 * cfg["calibration_years"]))
    com = [d for d in full if d >= start]
    if len(com) < cfg["min_obs"]:
        return {}, {"status": "CALIBRATION_FAILED", "base_acm": base.isoformat()}
    X = np.diff(np.array([[L[n].map[d] for n in names] for d in com]), axis=0)
    K, R = {}, {}
    for k in ("Y10_FIT", "RNY10", "TP10"):
        y = np.diff(np.array([acm[k].map[d] for d in com]))
        K[k], *_ = np.linalg.lstsq(X, y, rcond=None)
        R[k] = y - X @ K[k]
    b0 = [L[n].map[base] for n in names]
    rows, h = {}, 0
    for d in sorted(set(nowcast["NOM2Y"]) & set(nowcast["NOM10"])):
        if d <= base or d not in L["B3"].map or d not in L["B6"].map:
            continue
        h += 1
        if h > cfg["max_horizon_bd"]:
            break
        y2, y10 = [(L[n].map[d], 0.0) if d in L[n].map else nowcast[k][d] for n, k in (("Y2", "NOM2Y"), ("Y10", "NOM10"))]
        cur = [L["B3"].map[d], L["B6"].map[d], y2[0], y10[0]]        # el dato de la RBA manda sobre la estimación
        row = {"DATE": d, "H_BD": h, "BASE_DATE": base, "BASE_ACM": base}
        for k in K:
            row[k] = acm[k].map[base] + float(np.dot(K[k], np.array(cur) - np.array(b0)))
            # 2Y y 10Y fallan casi siempre a la vez: se suman con su signo, no en cuadratura (cota prudente)
            leg = abs(K[k][2] * y2[1] + K[k][3] * y10[1])
            row["ERR_" + k] = math.hypot(leg, rms_h(list(R[k]), h))
        rows[d] = row
    return rows, {"status": "OK", "base_acm": base.isoformat()}


def read_nowcast(root):
    out = {"NOM2Y": {}, "NOM10": {}}
    p = os.path.join(root, "data", "AUD_NOWCAST.csv")
    for k, e in (("NOM2Y", "ERR2Y_BP"), ("NOM10", "ERR10_BP")):
        err = dict(read_series(p, e))
        out[k] = {d: (v, err.get(d, float("nan"))) for d, v in read_series(p, k)}
    return out


def fmt(x, n=4):
    return "" if x is None or not math.isfinite(x) else "%.*f" % (n, x)


def write_csv(root, ccy, rows, model):
    path = os.path.join(root, "data", "est", "EST_TAIL_%s.csv" % ccy)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    old = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            old = {r["DATE"]: r for r in csv.DictReader(fh)}
    for d, r in rows.items():
        k = d.strftime("%Y%m%d")
        prev = old.get(k, {})
        old[k] = {"DATE": k, "H_BD": str(r["H_BD"]), "BASE_DATE": r["BASE_DATE"].strftime("%Y%m%d"),
                  "BASE_ACM": r["BASE_ACM"].strftime("%Y%m%d"), "MODEL": model}
        for c in ("NOM2Y", "NOM10Y", "BE10", "REAL10", "Y10_FIT", "RNY10", "TP10"):
            old[k][c] = fmt(r.get("NOM10" if c == "NOM10Y" else c))
        for c, s in (("ERR2Y_BP", "ERR2Y"), ("ERR10_BP", "ERR10"), ("ERRBE_BP", "ERRBE"), ("ERRREAL_BP", "ERRREAL"),
                     ("ERRRNY_BP", "ERR_RNY10"), ("ERRTP_BP", "ERR_TP10")):
            old[k][c] = fmt(r.get(s), 1)
        if not old[k]["NOM10Y"]:        # el nominal ya es oficial: se conserva lo que se estimó, para medir el error real
            for c in ("NOM2Y", "NOM10Y", "BE10", "REAL10", "ERR2Y_BP", "ERR10_BP", "ERRBE_BP", "ERRREAL_BP"):
                old[k][c] = prev.get(c, "")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=HEADER, lineterminator="\n")
        w.writeheader()
        for k in sorted(old):
            w.writerow({h: old[k].get(h, "") for h in HEADER})
    os.replace(tmp, path)


def bdays(a, b):
    n, d = 0, a
    while d < b:
        d += timedelta(days=1)
        n += d.weekday() < 5
    return n


def windows(calendar, rows, acm, off):
    """Cambio de 22 sesiones con el extremo estimado, para las últimas sesiones del calendario de §01-b.
    `off` = {pata: serie oficial}. Solo se rellena lo que el dato oficial no puede dar."""
    out = {}
    ds = sorted(rows)
    for i in range(max(WINDOW, len(calendar) - KEEP_SESSIONS), len(calendar)):
        t, t0 = calendar[i], calendar[i - WINDOW]
        e = [d for d in ds if d <= t]
        if not e or bdays(e[-1], t) > MAX_LAG_BD:
            continue
        r, w = rows[e[-1]], {"date": e[-1].isoformat()}
        for key, col, err, s in (("d_rny", "RNY10", "ERR_RNY10", acm["RNY10"]), ("d_tp", "TP10", "ERR_TP10", acm["TP10"]),
                                 ("d_fit", "Y10_FIT", "ERR_Y10_FIT", acm["Y10_FIT"]), ("d_nom", "NOM10", "ERR10", off.get("NOM10")),
                                 ("d_2y", "NOM2Y", "ERR2Y", off.get("NOM2Y")), ("d_be", "BE10", "ERRBE", off.get("BE10"))):
            if s is None or r.get(col) is None or e[-1] <= s.d[-1]:
                continue
            j = bisect.bisect_right(s.d, t0)
            if not j or bdays(s.d[j - 1], t0) > MAX_LAG_BD:
                continue
            w[key], w[key + "_err"] = round((r[col] - s.v[j - 1]) * 100, 1), round(r[err], 1)
        if len(w) > 1:
            out[t.isoformat()] = w
    return out


def archive(root, run_utc, cfg, g, a, acm, legs):
    """Guarda lo estimado hoy y mide lo ya publicado (est_track.py). AUD 2Y/10Y/BE vienen del nowcast P-8."""
    G, A = legs["GBP"], legs["AUD"]
    ry = {c: {k: dict(read_series(os.path.join(root, "data", "RY_G8_%s.csv" % c), k)) for k in ("BE10", "REAL10")} for c in ("GBP", "AUD")}
    off = {"GBP": {"NOM2Y": G["Y2"].map, "NOM10": G["Y10"].map, "BE10": G["BE"].map, "REAL10": ry["GBP"]["REAL10"]},
           "AUD": {"NOM2Y": A["Y2"].map, "NOM10": A["Y10"].map, "BE10": ry["AUD"]["BE10"]}}
    nan, tp = float("nan"), (("RNY10", "ERR_RNY10"), ("TP10", "ERR_TP10"))
    est = {"GBP": {}, "AUD": {}}
    for c, rows, cols in (("GBP", g, tp + (("NOM2Y", "ERR2Y"), ("NOM10", "ERR10"), ("BE10", "ERRBE"), ("REAL10", "ERRREAL"))), ("AUD", a, tp)):
        need = [legs[c][n].map for n in (("Y05", "Y1", "Y2", "Y5", "Y10") if c == "GBP" else ("B3", "B6", "Y2", "Y10"))]
        # una fila ACM con la curva arrastrada no es un dato oficial nuevo: no sirve para medir
        off[c].update({k: {d: v for d, v in acm[c][k].map.items() if all(d in m for m in need)} for k, _ in tp})
        for d, r in rows.items():
            est[c][d] = dict({k: (r[k], r.get(e, nan)) for k, e in cols if k in r}, H_BD=r["H_BD"])
    now = os.path.join(root, "data", "AUD_NOWCAST.csv")
    cols = {k: dict(read_series(now, k)) for k in ("NOM2Y", "NOM10", "BE10", "H_BD", "ERR2Y_BP", "ERR10_BP", "ERRBE_BP")}
    by = {c: TRACK.candidates(est[c], off[c], {k: (m[max(m)], max(m)) for k, m in off[c].items() if m}, cfg["model"]) for c in est}
    p8 = {d: {"H_BD": int(cols["H_BD"].get(d, 0)), "NOM2Y": (cols["NOM2Y"][d], cols["ERR2Y_BP"].get(d, nan)), "NOM10": (v, cols["ERR10_BP"].get(d, nan)),
              "BE10": (cols["BE10"].get(d, nan), cols["ERRBE_BP"].get(d, nan))}
          for d, v in cols["NOM10"].items() if d in cols["NOM2Y"] and off["AUD"]["NOM10"] and d > max(off["AUD"]["NOM10"])}
    by["AUD"] += TRACK.candidates(p8, off["AUD"], {k: (m[max(m)], max(m)) for k, m in off["AUD"].items() if m}, "EST_AUD")
    return TRACK.score(TRACK.append(root, run_utc, by), off)


def run(root=ROOT, write=True):
    with open(os.path.join(root, CONFIG), encoding="utf-8") as fh:
        cfg = json.load(fh)
    drv, acm, legs = load(root, cfg)
    can = os.path.join(root, "data", "usd_factor", "canonical.csv")
    cal = []
    if os.path.exists(can):
        with open(can, encoding="utf-8") as fh:
            cal = sorted(d for d in (parse_date(l.split(",", 1)[0]) for l in fh) if d)
    g, mg = estimate_gbp(cfg, drv, acm["GBP"], legs)
    a, ma = estimate_aud(cfg, drv, acm["AUD"], legs, read_nowcast(root))
    meta = {"schema": "g8.est_tails/1", "model": cfg["model"], "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "note": "ESTIMATE between official publications. Not an official observation; the §01-b signal never reads it.",
            "currencies": {}}
    G = legs["GBP"]
    for c, rows, m, off in (("GBP", g, mg, {"NOM10": G["Y10"], "NOM2Y": G["Y2"], "BE10": G["BE"]}), ("AUD", a, ma, {})):
        m["last_estimate"] = max(rows).isoformat() if rows else None
        m["source"] = cfg[c]["source"]
        if rows:
            r = rows[max(rows)]
            m["err_bp"] = {k: round(r[s], 1) for k, s in (("TP10", "ERR_TP10"), ("RNY10", "ERR_RNY10"), ("NOM10", "ERR10"), ("BE10", "ERRBE"),
                                                         ("REAL10", "ERRREAL")) if r.get(s) is not None and math.isfinite(r[s])}
            m["window22"] = windows(cal, rows, acm[c], off)
        meta["currencies"][c] = m
        if write:
            write_csv(root, c, rows, cfg["model"])
    if write:
        try:
            meta["score"] = archive(root, meta["generated_utc"], cfg, g, a, acm, legs)
        except Exception as e:                       # medir nunca puede dejar la página sin estimación
            print("AVISO est_track: %s: %s" % (type(e).__name__, e))
        tmp = os.path.join(root, OUT_JSON + ".tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        os.replace(tmp, os.path.join(root, OUT_JSON))
    return meta, {"GBP": g, "AUD": a}


def main():
    meta, _ = run()
    bad = False
    for c, m in meta["currencies"].items():
        print("%s: %s · última estimación %s · base ACM %s · error pb %s" % (c, m["status"], m["last_estimate"], m.get("base_acm"), m.get("err_bp")))
        bad = bad or m["status"] != "OK"
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
