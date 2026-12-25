#!/usr/bin/env python3
"""swpt_catchup.py — líneas swap de la Fed (H.4.1 / FRED SWPT): entran SOLAS (orden de Sander, 25-dic-2026).

Regla de Sander: un dato oficial entra sin que nadie lo lance ni lo apruebe. Hasta hoy las cinco cargas de SWPT.csv se
lanzaron a mano: el timer del VPS no ha publicado nunca y, además, solo mira el día oficial de la regla. Si la Fed retrasa la
publicación (jueves 24-dic), ese timer no volvía a mirar hasta el jueves siguiente.

Corre en las pasadas de intradía y solo consulta cuando TOCA: el dato es siempre el de un miércoles y sale el jueves a las
16:30 de Nueva York. Si ya tenemos el último miércoles publicado, no hace ninguna petición. Si falta, mira en cada pasada
hasta que aparece. Puede convivir con el timer del VPS: el que llega segundo encuentra el dato y no hace nada.

Fuente: API de FRED (FRED_API_KEY por nombre; nunca se imprime ni se guarda) y, si falla, el CSV público de FRED.
Publica por Ingest.publish: fusión sin huecos, revisiones retenidas y registro en data/_ingest.
"""
from __future__ import annotations

import os
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_swpt as F  # noqa: E402
from g8common import ingest as ING  # noqa: E402

JOB = "fetch_swpt"
NY = ZoneInfo("America/New_York")


def last_obs(path):
    try:
        with open(path, encoding="utf-8") as fh:
            days = [x[:10] for x in fh if x[:4].isdigit()]
        return date.fromisoformat(max(days))
    except (OSError, ValueError):
        return None


def due(last, now):
    """¿Ha pasado ya la hora de publicación del miércoles siguiente al último que tenemos?"""
    if last is None:
        return True
    pub = last + timedelta(days=8)                       # jueves siguiente al próximo miércoles
    return now.astimezone(NY) >= datetime(pub.year, pub.month, pub.day, 16, 30, tzinfo=NY)


def run(root=None):
    root = str(root or ING.ROOT)
    now = datetime.fromtimestamp((ING.TEST_CLOCK or time.time)(), tz=timezone.utc)
    last = last_obs(os.path.join(root, "data", F.OUT_NAME))
    if not due(last, now):
        print("[%s] último miércoles %s ya publicado: no toca consultar" % (JOB, last))
        return 0
    ctx = ING.Ingest(JOB, root=root, budget_s=90)
    rc = 1
    try:
        urls, key = F.fred_urls(), F._key()
        series, channel = {}, None
        for name, provider, url, parse in (("api", "fred_api", urls["api"] + "&api_key=" + key if key else None, F.parse_fred_json),
                                           ("fredgraph", "fred_graph", urls["graph"], F.parse_fredgraph_csv)):
            if not url:
                continue
            try:
                r = ctx.requests(provider, max_attempts=2).get(url, timeout=30)
                series, channel = parse(r.text), name
            except Exception as e:                       # noqa: BLE001 — sin la URL: puede llevar la clave
                print("[%s] %s no usable (%s)" % (JOB, name, type(e).__name__))
            if series:
                break
        if not series:
            ctx.fail("SWPT: sin observaciones (API y fredgraph)")
        else:
            rep = ctx.publish(F.OUT_NAME, F.render(series, "FRED.%s/%s" % (F.SERIES, channel)).encode("utf-8"))
            print("[%s] %s · último %s" % (JOB, rep.get("status"), max(series)))
            rc = 0
    except Exception as e:                               # noqa: BLE001
        ctx.fail("SWPT: %s" % type(e).__name__)
    return ctx.finish(rc)


if __name__ == "__main__":
    sys.exit(run())
