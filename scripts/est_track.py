#!/usr/bin/env python3
"""
est_track.py — v2.9.0 (24-dic-2026): archivo de lo que se ESTIMÓ y error medido cuando llega el dato oficial.

data/est/EST_LOG.csv solo crece: una fila por divisa, fecha y serie la primera vez que se publica la estimación, y otra cada
vez que cambia 0,1 pb o más mientras no exista el dato oficial. Una fila escrita nunca se modifica ni se borra.

Marcador (`score`): por divisa y serie, usa la PRIMERA estimación publicada de cada fecha, no la última.
    mae_bp        error absoluto medio             bias_bp   media con signo (+ = se estimó por encima)
    inside_pct    % dentro de ±1 error declarado (lo esperado es ~68)
    carry_mae_bp  error de no estimar nada y repetir el último dato oficial conocido ese día
    by_h          lo mismo por sesiones de desfase
Solo mide. No recalibra, no vota y no lo lee ningún motor. Lo llama est_tails.py.
"""
import csv
import math
import os

LOG = os.path.join("data", "est", "EST_LOG.csv")
HEADER = ["RUN_UTC", "CCY", "DATE", "SERIES", "EST", "ERR_BP", "CARRY", "CARRY_DATE", "H_BD", "MODEL"]
MIN_CHANGE = 0.001                                   # 0,1 pb en puntos porcentuales
BUCKETS = (("0", 0, 0), ("1-3", 1, 3), ("4-6", 4, 6), ("7+", 7, 99))


def read_log(root):
    path = os.path.join(root, LOG)
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def candidates(rows, official, carry, model):
    """rows = {fecha: {serie: (valor, error_pb), "H_BD": h}}. Solo fechas sin dato oficial todavía."""
    out = []
    for d in sorted(rows):
        for s in sorted(k for k in rows[d] if k != "H_BD"):
            v, e = rows[d][s]
            if v is None or not math.isfinite(v) or d in official.get(s, {}) or s not in carry:
                continue
            c, cd = carry[s]
            out.append({"DATE": d.strftime("%Y%m%d"), "SERIES": s, "EST": "%.4f" % v, "ERR_BP": "%.1f" % e if math.isfinite(e) else "",
                        "CARRY": "%.4f" % c, "CARRY_DATE": cd.strftime("%Y%m%d"), "H_BD": str(rows[d]["H_BD"]), "MODEL": model})
    return out


def append(root, run_utc, by_ccy):
    """Añade solo lo nuevo o lo que ha cambiado. Devuelve el archivo completo."""
    log = read_log(root)
    last = {(r["CCY"], r["DATE"], r["SERIES"]): r for r in log}
    new = []
    for ccy in sorted(by_ccy):
        for r in by_ccy[ccy]:
            prev = last.get((ccy, r["DATE"], r["SERIES"]))
            if prev and abs(float(prev["EST"]) - float(r["EST"])) < MIN_CHANGE - 1e-9:
                continue
            new.append(dict(r, RUN_UTC=run_utc, CCY=ccy))
    if new:
        path = os.path.join(root, LOG)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fresh = not os.path.exists(path) or os.path.getsize(path) == 0
        with open(path, "a", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=HEADER, lineterminator="\n")
            if fresh:
                w.writeheader()
            w.writerows(new)
    return log + new


def _stats(pts):
    n = len(pts)
    if not n:
        return {"n": 0}
    band = [abs(e) <= b for e, b, _ in pts if b is not None]
    return {"n": n, "mae_bp": round(sum(abs(e) for e, _, _ in pts) / n, 2), "bias_bp": round(sum(e for e, _, _ in pts) / n, 2),
            "inside_pct": round(100.0 * sum(band) / len(band)) if band else None,
            "carry_mae_bp": round(sum(abs(c) for _, _, c in pts) / n, 2)}


def score(log, official):
    """official = {divisa: {serie: {fecha: valor}}}."""
    first = {}
    for r in log:
        first.setdefault((r["CCY"], r["SERIES"], r["DATE"]), r)
    pts = {}
    for (ccy, s, d), r in first.items():
        off = {k.strftime("%Y%m%d"): v for k, v in official.get(ccy, {}).get(s, {}).items()} if (ccy, s) not in pts else pts[(ccy, s)][1]
        got = pts.setdefault((ccy, s), ([], off))[0]
        if d in off:
            got.append((int(r["H_BD"]), ((float(r["EST"]) - off[d]) * 100, float(r["ERR_BP"]) if r["ERR_BP"] else None,
                                        (float(r["CARRY"]) - off[d]) * 100)))
    out = {}
    for (ccy, s), (got, _) in sorted(pts.items()):
        m = _stats([p for _, p in got])
        m["pending"] = sum(1 for k in first if k[:2] == (ccy, s)) - m["n"]
        by = {name: _stats([p for h, p in got if lo <= h <= hi]) for name, lo, hi in BUCKETS}
        m["by_h"] = {k: v for k, v in by.items() if v["n"]}
        out.setdefault(ccy, {})[s] = m
    return out
