#!/usr/bin/env python3
"""usd_factor_candidate.py — v2.9.0: zona candidata de la dispersión del factor USD, solo para mostrarla.

La banda publicada (COMUN / MIXTO / DISPERSO) cambia tras 3 sesiones seguidas en otra zona. Aquí se cuenta cuántas van.
Mismas constantes y mismo bucle que usd_factor.bands_with_hysteresis, que no se toca (hash congelado). Si la banda que sale
de este bucle no coincide con la publicada, no se escribe nada: antes sin dato que con un dato contradictorio.
"""
import csv
import os

BAND_LO, BAND_HI, HYST = 30.0, 70.0, 3


def replay(pcts):
    """→ (banda confirmada, candidata o None, sesiones seguidas de la candidata)."""
    state = cand = None
    run = 0
    for p in pcts:
        if p is None:
            continue
        b = "COMUN" if p <= BAND_LO else ("DISPERSO" if p >= BAND_HI else "MIXTO")
        if state is None:
            state = b
        elif b != state:
            cand, run = b, (run + 1 if b == cand else 1)
            if run >= HYST:
                state, cand, run = b, None, 0
        else:
            cand, run = None, 0
    return state, cand, run


def add_candidate(data, canonical):
    """Añade dispersion.candidate si hay una. Devuelve True si cambia algo."""
    d = data.get("dispersion") if isinstance(data, dict) else None
    if not isinstance(d, dict) or not os.path.exists(canonical):
        return False
    pcts, last = [], None
    with open(canonical, encoding="utf-8", newline="") as fh:
        rd = csv.reader(fh)
        head = next(rd)
        k = head.index("D_pct")
        for r in rd:
            last = r[0][:10]
            pcts.append(float(r[k]) if r[k] not in ("", "nan") else None)
    before = d.get("candidate")
    d.pop("candidate", None)
    state, cand, run = replay(pcts)
    if last == data.get("as_of") and state == d.get("band") and cand:
        d["candidate"] = {"band": cand, "sessions": run, "needed": HYST}
    return d.get("candidate") != before
