#!/usr/bin/env python3
"""fetch_us_demand.py — §08: quién compra la deuda de EE. UU. (orden de Sander, 25-dic-2026: «LAS OTRAS PROCEDEN SIN PROBLEMA»).

Tres datos oficiales, gratuitos y sin clave:
  1. Tesoro de EE. UU. (TreasuryDirect, TA_WS): resultado de cada subasta de notas y bonos nominales a 2, 3, 5, 7, 10, 20 y
     30 años. Sale el mismo día, a las 13:00 de Nueva York. Quedan fuera letras, TIPS y notas de tipo variable.
  2. Fed de Nueva York (Primary Dealer Statistics): posición NETA de los dealers en bonos nominales por vencimiento. Es el
     saldo del miércoles y sale el jueves de la semana siguiente a las 16:15 de Nueva York.
  3. Fed de Nueva York (SOFR y sus percentiles): la COLA del repo, P99 − SOFR: lo que paga de más quien peor consigue
     dólares a un día contra bonos del Tesoro. Sale cada mañana con el dato del día hábil anterior. Orden de Sander,
     25-dic-2026 («ESTO PONLO»). TradingView no tiene los percentiles, por eso está aquí y no en el XCCY.

Solo describe: cada subasta contra las 12 anteriores del MISMO plazo y cada posición contra su propia historia. Sin umbrales,
sin voto y sin señal. No escribe ningún fichero que lean los motores ni los avisos.

Salidas (data/flows/): US_AUCTIONS.csv, US_DEALERS.csv y US_REPO_TAIL.csv (historia que nunca encoge) y US_DEMAND.json (lo que pinta la página).
"""
from __future__ import annotations

import csv
import io
import json
import math
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
from g8common import ingest as ING  # noqa: E402
from g8common import schedule as SC  # noqa: E402

JOB = "fetch_us_demand"
NY = ZoneInfo("America/New_York")
TA = "https://www.treasurydirect.gov/TA_WS/securities"
PD = "https://markets.newyorkfed.org/api/pd/get/%s.json"
RF = "https://markets.newyorkfed.org/api/rates/secured/sofr/search.json?startDate=%s&endDate=%s"
START = "2023-01-01"
TENORS = ["2-Year", "3-Year", "5-Year", "7-Year", "10-Year", "20-Year", "30-Year"]
BUCKETS = [("0-2Y", "PDPOSGSC-L2"), ("2-3Y", "PDPOSGSC-G2L3"), ("3-6Y", "PDPOSGSC-G3L6"), ("6-7Y", "PDPOSGSC-G6L7"),
           ("7-11Y", "PDPOSGSC-G7L11"), ("11-21Y", "PDPOSGSC-G11L21"), (">21Y", "PDPOSGSC-G21")]
LOOKBACK = 12            # subastas anteriores del mismo plazo
WEEKS = 156              # ventana máxima del percentil de los dealers
A_COLS = ["Date", "Tenor", "Cusip", "Reopening", "SizeBn", "HighYield", "BidToCover", "IndirectPct", "DirectPct", "DealerPct"]
D_COLS = ["Date"] + [b for b, _ in BUCKETS]
R_COLS = ["Date", "SOFR", "P75", "P99", "VolumeBn"]
R_YEAR, R_MONTH = 252, 22  # sesiones: percentil y máximo de la cola


def _f(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if v == v and abs(v) != float("inf") else None


def auction_day(r):
    """Día de la subasta, o vacío si la fecha no es legible: una fecha rota nunca entra en una comparación."""
    day = (r.get("competitiveAuctionCloseDate") or r.get("auctionDate") or "")[:10]
    try:
        return date.fromisoformat(day).isoformat()
    except ValueError:
        return ""


def offered_term(r):
    """Plazo que se vendió ese día. El Tesoro a veces reabre un bono viejo como deuda más corta: el 26-ene-2026 vendió un 2 años
    con el código de un 5 años de 2023, y el 25-feb-2025 un 5 años con el de un 7 años. «originalSecurityTerm» es el plazo con el
    que nació el bono; «securityTerm», lo que le queda («9-Year 10-Month» en una reapertura normal). Manda el segundo si es un
    plazo exacto de los nuestros; si no, el primero."""
    now = r.get("securityTerm") or ""
    return now if now in TENORS else r.get("originalSecurityTerm") or ""


def parse_auctions(rows):
    """Resultados → {(fecha, plazo, cusip): fila}. Una subasta sin resultado completo no entra."""
    out = {}
    for r in rows or []:
        if r.get("inflationProtected") == "Yes" or r.get("floatingRate") == "Yes" or r.get("tips") == "Yes":
            continue
        tenor = offered_term(r)
        day = auction_day(r)
        btc, hy = _f(r.get("bidToCoverRatio")), _f(r.get("highYield"))
        ind, dire, pd = (_f(r.get(k + "CompetitiveParAwarded")) for k in ("indirectBidders", "directBidders", "primaryDealers"))
        if tenor not in TENORS or not day or btc is None or hy is None or None in (ind, dire, pd) or ind + dire + pd <= 0:
            continue
        tot = ind + dire + pd                      # solo lo adjudicado en competencia: sin SOMA ni minoristas
        out[(day, tenor, r.get("cusip") or "")] = [
            day, tenor, r.get("cusip") or "", "Y" if r.get("reopening") == "Yes" else "N",
            "%.3f" % ((_f(r.get("offeringAmount")) or 0) / 1e9), "%.3f" % hy, "%.2f" % btc,
            "%.2f" % (100 * ind / tot), "%.2f" % (100 * dire / tot), "%.2f" % (100 * pd / tot)]
    return out


def parse_dealers(payload):
    """{fecha: millones USD}. El asterisco (dato no publicado) se salta: nunca se convierte en cero."""
    return {r["asofdate"]: _f(r.get("value")) for r in ((payload or {}).get("pd") or {}).get("timeseries") or []
            if r.get("asofdate") and _f(r.get("value")) is not None}


def parse_upcoming(rows, today):
    out = []
    for r in rows or []:
        term = offered_term(r)
        day = auction_day(r)
        if r.get("type") not in ("Note", "Bond") or term not in TENORS or not day or day < today:
            continue
        if r.get("inflationProtected") == "Yes" or r.get("floatingRate") == "Yes":
            continue
        size = _f(r.get("offeringAmount"))
        out.append({"date": day, "tenor": term, "size_bn": round(size / 1e9, 1) if size else None, "cusip": r.get("cusip") or ""})
    return sorted(out, key=lambda x: (x["date"], TENORS.index(x["tenor"])))


def _mean(v):
    return math.fsum(v) / len(v) if v else None


def auction_view(rows):
    out = []
    for t in TENORS:
        h = sorted((r for r in rows if r[1] == t), key=lambda r: r[0])
        if not h:
            continue
        last, prev = h[-1], h[-1 - LOOKBACK:-1]
        val = {"btc": float(last[6]), "indirect": float(last[7]), "direct": float(last[8]), "dealer": float(last[9])}
        avg = {k: _mean([float(r[i]) for r in prev]) for k, i in (("btc", 6), ("indirect", 7), ("direct", 8), ("dealer", 9))}
        view = None
        if len(prev) == LOOKBACK:
            up, few = val["btc"] >= avg["btc"], val["dealer"] <= avg["dealer"]
            view = "STRONGER" if up and few else "WEAKER" if not up and not few else "MIXED"
        out.append({"tenor": t, "date": last[0], "reopening": last[3] == "Y", "size_bn": float(last[4]), "high_yield": float(last[5]),
                    "n_prev": len(prev), "view": view, "history": [[r[0], float(r[6]), float(r[9])] for r in h[-1 - LOOKBACK:]],
                    **{k: round(v, 2) for k, v in val.items()},
                    **{k + "_avg": None if v is None else round(v, 2) for k, v in avg.items()}})
    return out


def dealer_view(rows):
    """rows: [[fecha, v1..v7 en millones]] ascendente, semanas completas."""
    if not rows:
        return {"as_of": None, "rows": []}
    by = {r[0]: r for r in rows}
    last = rows[-1]
    d0 = date.fromisoformat(last[0])

    def at(weeks):
        return by.get((d0 - timedelta(days=7 * weeks)).isoformat())       # sin esa semana exacta, el cambio queda vacío

    def line(name, pick):
        v = pick(last)
        prev = [pick(r) for r in rows[-1 - WEEKS:-1]]
        w1, w4 = at(1), at(4)
        return {"bucket": name, "net_bn": round(v / 1e3, 1),
                "chg1w_bn": None if w1 is None else round((v - pick(w1)) / 1e3, 1),
                "chg4w_bn": None if w4 is None else round((v - pick(w4)) / 1e3, 1),
                "pctile": round(100 * (math.fsum(x < v for x in prev) + 0.5 * math.fsum(x == v for x in prev)) / len(prev)) if len(prev) >= 52 else None,
                "n_weeks": len(prev), "history": [round(pick(r) / 1e3, 1) for r in rows[-53:]]}

    out = [line(b, lambda r, i=i: r[i + 1]) for i, (b, _) in enumerate(BUCKETS)]
    out.append(line("TOTAL", lambda r: math.fsum(r[1:])))
    pub = d0 + timedelta(days=15)                  # el miércoles siguiente se publica ocho días después, en jueves
    due = datetime(pub.year, pub.month, pub.day, 16, 15, tzinfo=NY).astimezone(timezone.utc)
    return {"as_of": last[0], "next_due_utc": due.strftime("%Y-%m-%dT%H:%M:%SZ"), "rows": out}


def parse_repo(payload):
    """{fecha: fila}. Un día sin SOFR o sin P99 se salta: nunca se rellena."""
    out = {}
    for x in (payload or {}).get("refRates") or []:
        v = [_f(x.get(k)) for k in ("percentRate", "percentPercentile75", "percentPercentile99")]
        if x.get("type") == "SOFR" and x.get("effectiveDate") and None not in v and v[2] >= v[1] >= 0 and v[2] >= v[0]:
            out[x["effectiveDate"]] = [x["effectiveDate"]] + ["%.2f" % k for k in v] + ["%.0f" % (_f(x.get("volumeInBillions")) or 0)]
    return out


def repo_view(rows):
    """Cola = P99 − SOFR en puntos básicos, contra su propia historia. Sin umbral y sin voto."""
    if not rows:
        return {"as_of": None}
    tail = [round((float(r[3]) - float(r[1])) * 100) for r in rows]
    prev, last = tail[-1 - R_YEAR:-1], rows[-1]
    hi = max(range(max(0, len(tail) - R_MONTH), len(tail)), key=lambda i: (tail[i], i))
    top = max(range(max(0, len(tail) - 1 - R_YEAR), len(tail)), key=lambda i: (tail[i], i))
    return {"as_of": last[0], "sofr": float(last[1]), "p75": float(last[2]), "p99": float(last[3]), "volume_bn": float(last[4]), "tail_bp": tail[-1],
            "chg1w_bp": tail[-1] - tail[-6] if len(tail) > 5 else None, "high1m_bp": tail[hi], "high1m_date": rows[hi][0],
            "high1y_bp": tail[top], "high1y_date": rows[top][0],
            "pctile": round(100 * (sum(x < tail[-1] for x in prev) + 0.5 * sum(x == tail[-1] for x in prev)) / len(prev)) if len(prev) >= 120 else None,
            "history": tail[-1 - R_YEAR:]}


def repo_due(day, cals):
    """Cuándo sale el SOFR siguiente a `day`: el dato es del próximo día hábil y se publica en el hábil posterior, hacia las 8:00 de Nueva York."""
    obs = SC.add_bd(cals, "US_REPO", date.fromisoformat(day), 1)
    pub = SC.add_bd(cals, "US_REPO", obs, 1)
    return datetime(pub.year, pub.month, pub.day, 8, 0, tzinfo=NY).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def missing_results(prev_doc, rows, today):
    """Subastas anunciadas que ya se celebraron (ayer o antes) y cuyo resultado no ha llegado. La usa follow()."""
    have = {(r[0], r[1]) for r in rows}
    known = ((prev_doc or {}).get("next_auctions") or []) + ((prev_doc or {}).get("missing_results") or [])
    return sorted({(x["date"], x["tenor"]) for x in known if x["date"] < today and (x["date"], x["tenor"]) not in have})


def follow(prev_doc, listed, both_read, rows, today):
    """Seguimiento de cada subasta anunciada hasta que se cierra con una causa. Una subasta no se olvida porque desaparezca del calendario.

    `listed`: anunciadas sin resultado según las listas del Tesoro (la de próximas y la de resultados, donde salen vacías).
    `both_read`: las dos listas se leyeron bien; solo entonces una ausencia quiere decir que el Tesoro la retiró.
    Cierres: resultado recibido · trasladada (mismo código, otra fecha a 14 días o menos; una reapertura normal va a un mes) · retirada
    por el Tesoro antes de su día. Lo que se celebró y no trae resultado sigue pendiente hasta que llegue, sin caducidad."""
    prev_doc = prev_doc or {}
    key = lambda x: (x["date"], x["tenor"])
    near = lambda a, b: abs((date.fromisoformat(a) - date.fromisoformat(b)).days) <= 14
    have = {(r[0], r[1]) for r in rows}
    now = {key(x): x for x in listed if key(x) not in have}
    closed, out = list(prev_doc.get("closed") or []), {k: dict(v) for k, v in now.items()}
    gone = {key(x): x for x in prev_doc.get("withdrawn") or []}
    known = {key(x): x for n in ("next_auctions", "missing_results", "withdrawn") for x in prev_doc.get(n) or []}
    withdrawn = []
    for k, x in sorted(known.items()):
        moved = next((d for d, t, c in [(r[0], r[1], r[2]) for r in rows] + [(y["date"], y["tenor"], y.get("cusip")) for y in now.values()]
                      if c and c == x.get("cusip") and t == k[1] and d != k[0] and near(d, k[0])), None)
        why = "result received" if k in have else None if k in now else "moved to " + moved if moved else None
        if why:
            closed.append({"date": k[0], "tenor": k[1], "why": why, "on": today})
        elif k in now:
            continue
        elif k in gone or (both_read and k[0] > today):
            if k[0] < today:
                closed.append({"date": k[0], "tenor": k[1], "why": "withdrawn by the Treasury", "on": today})
            else:
                withdrawn.append(x)
        else:
            out[k] = x
    order = lambda x: (x["date"], TENORS.index(x["tenor"]))
    left = sorted(out.values(), key=order)
    owed = set(missing_results({"next_auctions": left}, rows, today))
    return {"next_auctions": [x for x in left if key(x) not in owed], "missing_results": [x for x in left if key(x) in owed],
            "withdrawn": sorted(withdrawn, key=order), "closed": closed[-20:]}


def read_csv(path, cols):
    try:
        with open(path, encoding="utf-8") as fh:
            rows = list(csv.reader(fh))
    except OSError:
        return []
    return rows[1:] if rows and rows[0] == cols else []


def write(path, text):
    tmp = str(path) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)


def to_csv(cols, rows):
    b = io.StringIO()
    w = csv.writer(b, lineterminator="\n")
    w.writerow(cols)
    w.writerows(rows)
    return b.getvalue()


def run(root=None):
    root = Path(root or ING.ROOT)
    out = root / "data" / "flows"
    out.mkdir(parents=True, exist_ok=True)
    ctx = ING.Ingest(JOB, root=str(root), budget_s=110)
    now = datetime.fromtimestamp(ctx.now(), tz=timezone.utc).replace(microsecond=0)
    today = now.astimezone(NY).date().isoformat()
    web = ctx.requests("generic", max_attempts=2)
    try:
        doc = json.loads((out / "US_DEMAND.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        doc = {}
    ok = 0

    # 1 · subastas
    a = {(r[0], r[1], r[2]): r for r in read_csv(out / "US_AUCTIONS.csv", A_COLS)}
    first = START if not a else (date.fromisoformat(max(k[0] for k in a)) - timedelta(days=60)).isoformat()
    owed = [x["date"] for x in doc.get("missing_results") or []]
    first = min([first] + owed)                                          # lo pendiente se vuelve a pedir aunque sea antiguo
    listed, lists_ok = {}, 0
    try:
        got, named = {}, []
        for kind in ("Note", "Bond"):
            r = web.get("%s/search?format=json&type=%s&dateFieldName=issueDate&startDate=%s&endDate=%s"
                        % (TA, kind, first, (date.fromisoformat(today) + timedelta(days=21)).isoformat()), timeout=45)
            r.raise_for_status()
            got.update(parse_auctions(r.json()))
            named += parse_upcoming(r.json(), first)
        if not got:
            raise ValueError("ninguna subasta válida en la respuesta")
        same = {(k[0], k[2]) for k in got}                    # misma subasta con otro plazo: se sustituye, nunca se cuenta dos veces
        a = {k: v for k, v in a.items() if (k[0], k[2]) not in same}
        a.update(got)
        listed.update({(x["date"], x["tenor"]): x for x in named})
        lists_ok += 1
        ok += 1
    except Exception as e:                                               # noqa: BLE001
        ctx.fail("Subastas del Tesoro: %s" % str(e)[:120])
    try:
        r = web.get(TA + "/upcoming?format=json", timeout=30)
        r.raise_for_status()
        if not r.json():                                                 # siempre hay letras anunciadas: vacío es un fallo de la fuente
            raise ValueError("calendario vacío")
        listed.update({(x["date"], x["tenor"]): x for x in parse_upcoming(r.json(), today)})
        lists_ok += 1
    except Exception as e:                                               # noqa: BLE001
        ctx.degraded("Calendario de subastas: %s" % str(e)[:120])
    auctions = [a[k] for k in sorted(a, key=lambda k: (k[0], TENORS.index(k[1]), k[2]))]

    # 2 · dealers: solo semanas con los siete vencimientos
    d = {r[0]: [r[0]] + [float(x) for x in r[1:]] for r in read_csv(out / "US_DEALERS.csv", D_COLS)}
    try:
        cols = []
        for _, key in BUCKETS:
            r = web.get(PD % key, timeout=30)
            r.raise_for_status()
            cols.append(parse_dealers(r.json()))
        weeks = set.intersection(*(set(c) for c in cols))
        if not weeks:
            raise ValueError("ninguna semana completa en la respuesta")
        d.update({w: [w] + [c[w] for c in cols] for w in weeks if w >= START})
        ok += 1
    except Exception as e:                                               # noqa: BLE001
        ctx.fail("Posiciones de los dealers: %s" % str(e)[:120])
    dealers = [d[k] for k in sorted(d)]

    # 3 · cola del repo
    t = {r[0]: r for r in read_csv(out / "US_REPO_TAIL.csv", R_COLS)}
    try:
        r = web.get(RF % (START if not t else (date.fromisoformat(max(t)) - timedelta(days=30)).isoformat(), today), timeout=30)
        r.raise_for_status()
        got = parse_repo(r.json())
        if not got:
            raise ValueError("ningún día válido en la respuesta")
        t.update(got)
        ok += 1
    except Exception as e:                                               # noqa: BLE001
        ctx.fail("Cola del repo (SOFR P99): %s" % str(e)[:120])
    repo = [t[k] for k in sorted(t)]

    if not ok:
        return ctx.finish(1)
    track = follow(doc, listed.values(), lists_ok == 2, auctions, today)
    write(out / "US_AUCTIONS.csv", to_csv(A_COLS, auctions))
    write(out / "US_DEALERS.csv", to_csv(D_COLS, [[r[0]] + ["%.0f" % x for x in r[1:]] for r in dealers]))
    write(out / "US_REPO_TAIL.csv", to_csv(R_COLS, repo))
    write(out / "US_DEMAND.json", json.dumps({
        "version": 1, "generated_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "lookback": LOOKBACK,
        "sources": {"auctions": "US Treasury, TreasuryDirect", "dealers": "New York Fed, Primary Dealer Statistics", "repo": "New York Fed, SOFR percentiles"},
        "auctions": auction_view(auctions), **track, "dealers": dealer_view(dealers), "repo": repo_view(repo),
        "repo_next_due_utc": repo_due(repo[-1][0], SC.load_calendars()) if repo else None}, indent=1) + "\n")
    print("[%s] subastas %d (última %s) · dealers %d semanas (última %s) · repo %d días (último %s)" % (
        JOB, len(auctions), auctions[-1][0] if auctions else "—", len(dealers), dealers[-1][0] if dealers else "—",
        len(repo), repo[-1][0] if repo else "—"))
    return ctx.finish(0 if ok == 3 else 1)


if __name__ == "__main__":
    sys.exit(run())
