"""Segunda consulta al BCE cuando su respuesta llega atrasada (24-dic-2026).

Medido el 24-dic: a las 13:24 UTC el portal del BCE devolvió el €STR con Last-Modified del día anterior (el dato del 23
estaba publicado desde las 07:05 UTC), y a las 13:29 dos de los seis plazos de la curva venían con un día menos que los
otros cuatro. HTTP 200 y contenido válido: ningún reintento lo detecta y se anotaba como «consultada sin novedad».

Regla: si ya pasó la hora oficial de publicación y falta el último día hábil TARGET, se pregunta UNA vez más con una
ventana corta y una dirección distinta. Solo se AÑADEN fechas posteriores a la última recibida: nunca se corrige ni se
borra nada. Si la segunda consulta falla, vale la primera. Solo actúa donde el workflow lo pide (G8_ECB_RECHECK=1).
"""
import csv
import os
from datetime import datetime, timedelta, timezone
from io import StringIO
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from . import schedule as SC

BASE = "https://data-api.ecb.europa.eu/service/data"
BERLIN = ZoneInfo("Europe/Berlin")


def enabled():
    return os.environ.get("G8_ECB_RECHECK") == "1"


def due_obs(now, hhmm, cals):
    """Última observación (YYYYMMDD) que el BCE ya debe haber publicado en `now`. Publica en día TARGET el hábil anterior."""
    local = now.astimezone(BERLIN)
    day = local.date()
    if (local.hour, local.minute) < tuple(int(x) for x in hhmm.split(":")):
        day -= timedelta(days=1)
    while not SC.is_bd(cals, "TARGET", day):
        day -= timedelta(days=1)
    return SC.add_bd(cals, "TARGET", day, -1).strftime("%Y%m%d")


def parse(text):
    """CSV SDMX del BCE → {clave completa: [(YYYYMMDD, valor)]}."""
    out = {}
    for r in csv.DictReader(StringIO(text or "")):
        try:
            day = datetime.strptime((r.get("TIME_PERIOD") or "").strip(), "%Y-%m-%d").strftime("%Y%m%d")
            value = float((r.get("OBS_VALUE") or "").strip())
        except ValueError:
            continue
        if value != value or (r.get("OBS_STATUS") or "").strip().upper() == "M":
            continue
        out.setdefault((r.get("KEY") or "").strip(), []).append((day, value))
    return {k: sorted(v) for k, v in out.items()}


def recheck(got, dataset, template, hhmm, http, now=None, cals=None):
    """got: {código: filas}. Devuelve el mismo dict con las fechas nuevas añadidas a los códigos atrasados."""
    if not enabled() or not got:
        return got
    now = now or datetime.now(timezone.utc)
    try:
        need = due_obs(now, hhmm, cals or SC.load_calendars())
        late = sorted(c for c, rows in got.items() if rows and rows[-1][0] < need)
        if not late:
            return got
        # ventana corta que cambia con la hora: la dirección nunca coincide con la de una consulta anterior del día
        start = (now - timedelta(days=12 + now.hour)).strftime("%Y-%m-%d")
        url = "%s/%s/%s?%s" % (BASE, dataset, template.format("+".join(late)),
                               urlencode({"startPeriod": start, "format": "csvdata", "detail": "dataonly"}))
        response = http.get(url, headers={"Accept": "text/csv"}, timeout=45)
        response.raise_for_status()
        fresh = parse(response.text)
    except Exception as exc:                              # la primera respuesta sigue siendo válida
        print("BCE · segunda consulta no disponible (%s): se conserva la primera" % exc)
        return got
    out = dict(got)
    for code in late:
        key = "%s.%s" % (dataset, template.format(code))
        extra = [r for r in fresh.get(key, []) if r[0] > got[code][-1][0]]
        out[code] = got[code] + extra
        print("BCE · %s venía hasta %s (exigible %s); segunda consulta: %s" % (
            code, got[code][-1][0], need, "+%d hasta %s" % (len(extra), extra[-1][0]) if extra else "sin novedad"))
    return out
