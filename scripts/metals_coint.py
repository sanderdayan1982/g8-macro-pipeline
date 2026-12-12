# -*- coding: utf-8 -*-
"""metals_coint.py — t645u (OWNER 12-dic-2026) · Tarea 1: cointegración en el gate QUALITY del MDP.

Regla PRE-REGISTRADA el 12-dic-2026 (no se ajusta a la vista de los resultados):
- Datos: las mismas series en niveles que el MDP publica esa semana como regresores
  (oro: be, slope, log_nfa y DXY, más real y real_brk si gana «enhanced»; plata: la spec
  elegida, hoy log_xau). y = ln(metal).
- Frecuencia semanal, cierre del viernes. Cada viernes se toma el último dato PUBLICADO en
  ese viernes, no solo observado (cero look-ahead, orden t646u punto 3).
- Ventana móvil: las últimas 520 semanas (≈ 10 años).
- Test principal: Engle-Granger sobre la regresión estática por MCO en niveles, con constante
  (statsmodels.tsa.stattools.coint, trend="c", autolag="AIC"; valores de MacKinnon para el
  número de regresores). Nunca sobre el residuo del filtro de Kalman TVP.
- Segunda opinión: Johansen (traza), det_order=0, k_ar_diff=1; rango al 5 %. Se muestra, no decide.
- Gate: coint_ok = EG p < 0,05. Si coint_ok es falso, QUALITY = REVIEW («no cointegration»),
  el régimen calculado se conserva y regime_valid = false.
"""
import numpy as np
import pandas as pd
from pandas.tseries.holiday import USFederalHolidayCalendar
from pandas.tseries.offsets import CustomBusinessDay

COINT_WINDOW_WEEKS = 520
COINT_ALPHA = 0.05
COINT_RULE = "EG p<0.05 on static OLS levels, 520w, pre-registered 2026-12-12"
COINT_LAG_RULE = ("Friday close; last value PUBLISHED by that Friday (US business days): prices T+0; "
                  "BE10, DGS10-EFFR slope, REAL10 and NFA (DebtToPenny, WRESBAL, WTREGEN) T+1; "
                  "DXY (H.10, released on Mondays) up to the previous Friday")
CONTRACT = "MFV_G8_STATE/2"
SIGNAL_DEF = "z*risk_w (no COT multiplier) since t645u 2026-12-12"
NO_COINT_REASON = "no cointegration"

USBD = CustomBusinessDay(calendar=USFederalHolidayCalendar())

# Columna del panel diario -> regla de publicación respecto a la fecha de observación.
#   ("bd", n): publicado n días hábiles US después de la observación.
#   ("h10", None): H.10 semanal; los datos de la semana salen el lunes siguiente.
PUBLICATION = {
    "LOGPX": ("bd", 0), "LOGXAU": ("bd", 0), "HG_ORTH": ("bd", 0),
    "BE": ("bd", 1), "SL": ("bd", 1), "LOGNFA": ("bd", 1), "REAL": ("bd", 1),
    "DXY": ("h10", None),
}
# Nombre del regresor en el MDP -> columna del panel diario.
DRIVER_COLUMN = {"be": "BE", "slope": "SL", "log_nfa": "LOGNFA", "real": "REAL", "real_brk": "REAL_BRK",
                 "log_xau": "LOGXAU", "hg_orth": "HG_ORTH", "dxy": "DXY"}
GOLD_BASE_SPEC = ["be", "slope", "log_nfa", "dxy"]


def publication_cutoff(friday, rule):
    """Última fecha de observación ya publicada en ese viernes."""
    friday = pd.Timestamp(friday)
    kind, n = rule
    if kind == "bd":
        last_pub_day = USBD.rollback(friday)          # día de publicación ≤ viernes
        return last_pub_day if n == 0 else last_pub_day - n * USBD
    if kind == "h10":
        return friday - pd.Timedelta(days=7)
    raise ValueError("regla de publicación desconocida: %r" % (rule,))


def friday_panel(daily, columns, rate_break=None):
    """Panel de viernes con el último dato publicado en cada viernes. daily: panel diario
    as-of (valor en d = última observación ≤ d), el mismo que construye el MDP."""
    daily = daily.sort_index()
    fridays = pd.date_range(daily.index.min(), daily.index.max(), freq="W-FRI")
    out = pd.DataFrame(index=fridays)
    right = pd.DataFrame({"CUT": daily.index.astype("datetime64[ns]")})
    for col in columns:
        base = "REAL" if col == "REAL_BRK" else col
        if base not in PUBLICATION:
            raise ValueError("serie sin regla de publicación: %s" % col)
        cuts = pd.DatetimeIndex([publication_cutoff(f, PUBLICATION[base]) for f in fridays]).astype("datetime64[ns]")
        left = pd.DataFrame({"CUT": cuts})
        r = right.assign(VAL=daily[base].to_numpy(float))
        m = pd.merge_asof(left, r, on="CUT", direction="backward")
        vals = m["VAL"].to_numpy(float)
        if col == "REAL_BRK":
            if rate_break is None:
                raise ValueError("REAL_BRK requiere rate_break")
            vals = vals * (fridays >= pd.Timestamp(rate_break)).astype(float)
        out[col] = vals
    return out.replace([np.inf, -np.inf], np.nan).dropna()


def eg_test(y, X):
    """Engle-Granger: MCO estático en niveles con constante + ADF del residuo (MacKinnon)."""
    from statsmodels.tsa.stattools import coint
    stat, p, _crit = coint(np.asarray(y, float), np.asarray(X, float), trend="c", autolag="AIC")
    return float(stat), float(p)


def johansen_rank(Y):
    """Rango de cointegración de Johansen (traza) al 5 %, det_order=0, k_ar_diff=1."""
    from statsmodels.tsa.vector_ar.vecm import coint_johansen
    res = coint_johansen(np.asarray(Y, float), 0, 1)
    rank = 0
    for r in range(len(res.lr1)):
        if res.lr1[r] > res.cvt[r, 1]:
            rank = r + 1
        else:
            break
    return int(rank)


def coint_ok_from_p(p):
    return bool(p is not None and np.isfinite(p) and p < COINT_ALPHA)


def apply_gate(quality, coint_ok):
    """Devuelve (quality, regime_valid, razón). Gana lo más restrictivo."""
    if coint_ok:
        return quality, True, None
    return "REVIEW", False, NO_COINT_REASON


def spec_for(name, driver_names):
    regs = [d for d in driver_names if d != "const"]
    if name == "XAU":
        regs = regs + ["dxy"]
    unknown = [r for r in regs if r not in DRIVER_COLUMN]
    if unknown:
        raise ValueError("regresor sin serie diaria para el test: %s" % ",".join(unknown))
    return regs


def _window_test(daily, regs, rate_break):
    cols = ["LOGPX"] + [DRIVER_COLUMN[r] for r in regs]
    fp = friday_panel(daily, cols, rate_break=rate_break)
    if len(fp) < COINT_WINDOW_WEEKS:
        raise ValueError("ventana insuficiente: %d viernes completos < %d" % (len(fp), COINT_WINDOW_WEEKS))
    w = fp.iloc[-COINT_WINDOW_WEEKS:]
    y = w["LOGPX"].to_numpy(float)
    X = w[cols[1:]].to_numpy(float)
    stat, p = eg_test(y, X)
    rank = johansen_rank(w[cols].to_numpy(float))
    return {"stat": stat, "p": p, "rank": rank,
            "start": w.index[0].date().isoformat(), "end": w.index[-1].date().isoformat()}


def coint_metal(name, daily, driver_names, rate_break=None):
    """Campos coint_* del JSON de estado para un metal. Nunca lanza: si el test no se
    puede calcular, coint_ok = false (gate en REVIEW) y coint_error explica por qué."""
    out = {"coint_eg_stat": None, "coint_eg_p": None, "coint_johansen_rank": None,
           "coint_window_weeks": COINT_WINDOW_WEEKS, "coint_window_start": None, "coint_window_end": None,
           "coint_ok": False, "coint_rule": COINT_RULE, "coint_spec": None, "coint_lag_rule": COINT_LAG_RULE}
    if name == "XAU":
        out["coint_eg_p_base"] = None
    try:
        if daily is None or len(daily) == 0:
            raise ValueError("sin panel diario")
        regs = spec_for(name, driver_names)
        out["coint_spec"] = regs
        t = _window_test(daily, regs, rate_break)
        out.update({"coint_eg_stat": round(t["stat"], 4), "coint_eg_p": round(t["p"], 6),
                    "coint_johansen_rank": t["rank"], "coint_window_start": t["start"],
                    "coint_window_end": t["end"], "coint_ok": coint_ok_from_p(t["p"])})
    except Exception as exc:  # noqa: BLE001 — el gate falla cerrado (REVIEW), nunca en silencio
        out["coint_ok"] = False
        out["coint_error"] = str(exc)[:300]
    if name == "XAU":
        # Informativo, no decide: especificación base del oro (be, slope, log_nfa, DXY).
        try:
            regs = out["coint_spec"]
            if regs == GOLD_BASE_SPEC and out["coint_eg_p"] is not None:
                out["coint_eg_p_base"] = out["coint_eg_p"]
            else:
                out["coint_eg_p_base"] = round(_window_test(daily, GOLD_BASE_SPEC, rate_break)["p"], 6)
        except Exception as exc:  # noqa: BLE001
            out["coint_base_error"] = str(exc)[:300]
    return out
