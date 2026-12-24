#!/usr/bin/env python3
"""policy_daily_check.py — los cinco tipos oficiales, leídos en el banco central y aplicados SOLOS (25-dic-2026).

Órdenes literales de Sander (25-dic-2026):
  1. «El sistema mira cada día la web oficial de cada banco y compara el tipo con el nuestro. Si coincide, la nota se
     renueva sola, con la prueba guardada.»
  2. «Si un banco central cambia su tipo pues yo debo adaptarme a ese cambio y cogerlo … todos los cambios que hagan
     ellos deberían entrar en los dashboards automáticamente.»  → Un cambio de tipo entra SIN aprobación de nadie.

Qué lee (siempre el banco central, nunca un tercero):
  GB  página «Interest rates and Bank Rate» del BoE        tipo + próxima reunión
  JP  portada en inglés del BoJ                            Complementary Deposit Facility, fecha efectiva + próxima reunión
  CH  RSS de tipos del SNB                                 SNBLZ (SNB policy rate) con su fecha
  AU  página «Cash Rate Target» de la RBA                  tabla con fechas efectivas (también la ya anunciada)
  NZ  libro B2 del RBNZ que ya publica el VPS (data/NZD_OCR_RBNZ.csv). La página del RBNZ devuelve 403 a los
      programas: se respeta ese bloqueo y NO se intenta rodear.
  (USD, EUR y CAD ya entran solos: FRED IORB, BCE DFR y BoC Valet en fetch_floor_spreads.py.)

Qué escribe:
  data/_ingest/policy_check.json          última lectura por banco (health_monitor la usa por delante de la nota)
  data/_ingest/policy_check_log.jsonl     una línea por banco y consulta: URL, HTTP, sha256, texto leído, tipo
  data/_ingest/policy_decisions_auto.csv  cambios de tipo leídos solos (los usan los descargadores de *_POLICY.csv)
  data/<CC>_POLICY.csv · data/NZD_OCR.csv el tipo nuevo desde su fecha efectiva, con las mismas protecciones de siempre

Protección contra una lectura equivocada (automática, nunca una aprobación humana): un cambio normal (hasta 0,50, en
pasos de 0,05 y con una reunión en los últimos 10 días) entra a la primera. Uno raro necesita que una SEGUNDA consulta,
al menos 30 minutos después, lea lo mismo; entonces entra solo.

Cuándo mira: una vez al día (pasada diaria), por si hay un movimiento de urgencia. Con --intraday (pasadas de
intradía) solo consulta los bancos que se han reunido hoy o en los tres días anteriores, o que tienen algo sin cerrar.

Vigencia: máximo 7 días y nunca más allá de la próxima reunión. En día de decisión, un tipo que no cambia no se renueva
antes de las 21:00 UTC; uno que cambia entra en cuanto la web lo publica.
"""
from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import math
import os
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import health_evidence as HE  # noqa: E402
from g8common import cb_direct as CB  # noqa: E402
from g8common import ingest as ING  # noqa: E402
from g8common import policy_decisions as PD  # noqa: E402
from g8common import schedule as SC  # noqa: E402
from g8common import series as S  # noqa: E402

JOB = "policy_daily_check"
SCHEMA = "G8_POLICY_CHECK/1"
STATE_REL = os.path.join("data", "_ingest", "policy_check.json")
LOG_REL = os.path.join("data", "_ingest", "policy_check_log.jsonl")
UA = "g8-macro-pipeline/1.0 (https://github.com/sanderdayan1982/g8-macro-pipeline)"
MAX_DAYS = 7
DECISION_HOUR_UTC = 21
NORMAL_STEP, NORMAL_MOVE, NORMAL_DAYS = 0.05, 0.50, 10
CONFIRM_AFTER = timedelta(minutes=30)
MEETING_WINDOW_DAYS = 3             # día de la reunión y los tres siguientes: también en intradía
WAIT_DAYS = 5                       # margen para que la fuente oficial refleje la reunión
AUTO_HEADER = ["country", "effective_date", "rate", "announced_date", "source", "verified"]
URLS = {
    "GB_POLICY.csv": "https://www.bankofengland.co.uk/monetary-policy/the-interest-rate-bank-rate",
    "JP_POLICY.csv": "https://www.boj.or.jp/en/index.htm",
    "CH_POLICY.csv": "https://www.snb.ch/public/en/rss/interestRates",
    "AU_POLICY.csv": "https://www.rba.gov.au/statistics/cash-rate/",
    "NZD_OCR.csv": "https://www.rbnz.govt.nz/statistics/series/exchange-and-interest-rates/wholesale-interest-rates",
}
PROVIDER = {"GB_POLICY.csv": "boe", "JP_POLICY.csv": "boj", "CH_POLICY.csv": "snb", "AU_POLICY.csv": "rba"}
NUM = r"(-?\d{1,2}(?:\.\d+)?)"


class CheckError(ValueError):
    pass


def plain(text):
    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", text or "")
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]*>", " ", text)).replace("\u2212", "-")).strip()


def _day(text, *formats):
    text = re.sub(r"\s+", " ", text.strip())
    for f in formats:
        try:
            return datetime.strptime(text, f).date()
        except ValueError:
            pass
    raise CheckError("fecha ilegible: %r" % text[:40])


def trailing_start(rows):
    """Primera fecha del último tramo con el mismo tipo (rows ordenadas: fecha, tipo, …)."""
    start = rows[-1][0]
    for r in reversed(rows):
        if r[1] != rows[-1][1]:
            break
        start = r[0]
    return start


def parse_boe(text, today):
    t = plain(text)
    m = re.search(r"Current Bank Rate\s*" + NUM + r"\s*%", t)
    if not m:
        raise CheckError("BoE: no aparece «Current Bank Rate»")
    n = re.search(r"Next due:?\s*(\d{1,2} [A-Z][a-z]+ \d{4})", t[m.end():m.end() + 120])
    return {"rate": float(m.group(1)), "next": _day(n.group(1), "%d %B %Y") if n else None,
            "text": t[m.start():m.end() + (n.end() if n else 0)][:200]}


def parse_boj(text, today):
    t = plain(text)
    m = re.search(r"Interest Rate Applied to the Complementary Deposit Facility\s*" + NUM
                  + r"\s*%\s*since ([A-Z][a-z]+ \d{1,2}, \d{4})", t)
    if not m:
        raise CheckError("BoJ: no aparece el tipo de la Complementary Deposit Facility")
    eff, rate = _day(m.group(2), "%B %d, %Y"), float(m.group(1))
    nxt = None
    n = re.search(r"Next Monetary Policy Meeting Date\s*([A-Z][a-z]+) \d{1,2} and (?:([A-Z][a-z]+) )?(\d{1,2}), (\d{4})", t)
    if n:
        nxt = _day("%s %s, %s" % (n.group(2) or n.group(1), n.group(3), n.group(4)), "%B %d, %Y")
    out = {"rate": rate, "effective": eff, "next": nxt, "text": (m.group(0) + (" · " + n.group(0) if n else ""))[:240]}
    if eff > today:                     # anunciado, todavía no efectivo
        out.update(rate=None, effective=None, upcoming=(eff, rate))
    return out


def parse_snb(text, today):
    rows = re.findall(r"<title>\s*CH: " + NUM + r" SNBLZ (\d{4}-\d{2}-\d{2}) SNB", text or "")
    if not rows:
        raise CheckError("SNB: el RSS no trae SNBLZ (policy rate)")
    rows = sorted((date.fromisoformat(d), float(v)) for v, d in rows)
    d, v = rows[-1]
    if d > today or (today - d).days > MAX_DAYS:
        raise CheckError("SNB: último SNBLZ del %s, fuera de plazo" % d)
    return {"rate": v, "effective": trailing_start(rows), "next": None, "obs": d, "text": "SNBLZ %.2f · %s" % (v, d)}


def parse_rba(text, today):
    t = plain(text)
    rows = re.findall(r"(\d{1,2} [A-Z][a-z]{2} \d{4}) ([+-]?\d+\.\d{2}) (\d{1,2}\.\d{2})(?!\d)", t)
    rows = sorted((_day(d, "%d %b %Y"), float(v), "%s %s %s" % (d, c, v)) for d, c, v in rows)
    past, ahead = [r for r in rows if r[0] <= today], [r for r in rows if r[0] > today]
    if not past:
        raise CheckError("RBA: la tabla del Cash Rate Target no se puede leer")
    out = {"rate": past[-1][1], "effective": trailing_start(past), "next": None, "text": rows[-1][2]}
    if ahead and ahead[0][1] != past[-1][1]:
        out["upcoming"] = (ahead[0][0], ahead[0][1])
    return out


PARSERS = {"GB_POLICY.csv": parse_boe, "JP_POLICY.csv": parse_boj, "CH_POLICY.csv": parse_snb, "AU_POLICY.csv": parse_rba}


def read_nz(root, today):
    body = (root / "data" / CB.NZ_RBNZ_FILE).read_bytes()
    rows, state, warns = CB.read_rbnz_ocr(body.decode("utf-8"), today, SC.load_calendars(str(root)))
    d = datetime.strptime(rows[-1][0], "%Y%m%d").date()
    if state != "fresh" or (today - d).days > MAX_DAYS:
        raise CheckError("RBNZ: la tabla oficial B2 va tarde (último %s)%s" % (d, " · " + "; ".join(warns) if warns else ""))
    eff = trailing_start([(datetime.strptime(k, "%Y%m%d").date(), v) for k, v in rows])
    return {"rate": rows[-1][1], "effective": eff, "next": None, "obs": d, "text": "B2 INM.DP1.N %.2f · %s" % (rows[-1][1], d)}, body


def same(a, b):
    return math.isclose(a, b, abs_tol=1e-8, rel_tol=0)


def known(country, note, decisions, today):
    """Tipo vigente que ya conocemos: (tipo, fecha efectiva) más reciente entre la nota y las decisiones."""
    best = (HE._parse_date(note["effective_on_or_before"]), float(note["rate"]))
    for d in decisions:
        if d["country"] == country and best[0] <= d["effective"] <= today:
            best = (d["effective"], d["rate"])
    return best[1], best[0]


def is_normal(old, new, today, days):
    steps = (new - old) / NORMAL_STEP
    return (abs(new - old) <= NORMAL_MOVE + 1e-9 and abs(steps - round(steps)) < 1e-6
            and any(0 <= (today - d).days <= NORMAL_DAYS for d in days))


def add_decision(root, country, effective, rate, announced, url, run_id):
    """Apunta el cambio leído en la web oficial. Una fila por fecha efectiva y tipo; solo crece."""
    if any(d["country"] == country and d["effective"] == effective and same(d["rate"], rate) for d in PD.load(str(root))):
        return False
    path = root / PD.AUTO_FILE
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    if not path.exists():
        w.writerow(AUTO_HEADER)
    w.writerow([country, effective, "%.4f" % rate, announced, url, "automatico %s" % run_id])
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(out.getvalue())
    return True


def render(rows):
    f = io.StringIO(newline="")
    w = csv.writer(f)
    w.writerow(["DATE", "OPEN", "HIGH", "LOW", "CLOSE", "VOLUME"])
    for d, value in rows:
        v = "%.4f" % value
        w.writerow([d, v, v, v, v, "0"])
    return f.getvalue().encode("utf-8")


def apply_to_series(ctx, root, name, country, rate, effective, today):
    """Lleva el tipo oficial a la serie desde su fecha efectiva. Manda el banco central (Acta P-4)."""
    rows = PD.read_published(str(root / "data" / name))
    if not rows:
        return None
    k0, last = effective.strftime("%Y%m%d"), rows[-1][0]
    fixed = [(k, rate if k >= k0 else v) for k, v in rows]
    fixed, _, _ = PD.apply(fixed, country, [{"country": country, "effective": effective, "rate": rate}], today)
    if fixed == rows or (last >= k0 and same(rows[-1][1], rate)):
        return None                     # ya lo refleja: la prolongación diaria sigue siendo del descargador
    return ctx.publish(name, render(fixed))


def due(old, days, today):
    """¿Hace falta mirar este banco en una pasada de intradía? Solo si hay reunión reciente o algo sin cerrar."""
    if not old or old.get("result") not in ("MATCH", "CHANGED"):
        return True
    recent = [d for d in days if 0 <= (today - d).days <= MEETING_WINDOW_DAYS]
    return bool(recent) and not (old["result"] == "CHANGED" and old["checked_at"][:10] >= str(max(recent)))


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def run(root=None, intraday=False):
    root = Path(root or ING.ROOT)
    skip = set()
    if intraday:
        today = datetime.fromtimestamp((ING.TEST_CLOCK or time.time)(), tz=timezone.utc).date()
        state = HE.read_json(root / STATE_REL).get("checks") or {}
        skip = {n for n in URLS if not due(state.get(n), HE._calendar_dates(root, HE.POLICY_CB[n]) or [], today)}
        if len(skip) == len(URLS):
            print("[%s] sin reuniones recientes ni nada pendiente: basta la consulta diaria" % JOB)
            return 0
    ctx = ING.Ingest(JOB, root=str(root), budget_s=100)
    now = datetime.fromtimestamp(ctx.now(), tz=timezone.utc).replace(microsecond=0)
    today = now.date()
    policies = json.loads((root / "sources" / "policy_evidence.json").read_text(encoding="utf-8"))["policies"]
    prev = HE.read_json(root / STATE_REL).get("checks") or {}
    checks, lines, rc = {}, [], 0
    for name in sorted(policies):
        if name in skip:
            checks[name] = prev[name]
            continue
        note, url, cc = policies[name], URLS.get(name), HE.POLICY_CB[name]
        old = prev.get(name) or {}
        entry = {k: old.get(k) for k in ("rate", "effective_on_or_before", "verified_at", "expires_at", "source")}
        entry.update(checked_at=iso(now), url=url)
        line = {"checked_at": iso(now), "run_id": ctx.run_id, "file": name, "url": url}
        days = HE._calendar_dates(root, cc) or []
        try:
            if name == "NZD_OCR.csv":
                reading, body = read_nz(root, today)
                line["via"] = "data/%s (libro B2 oficial del RBNZ, descargado por el VPS)" % CB.NZ_RBNZ_FILE
            else:
                resp = ctx.requests(provider=PROVIDER[name]).get(url, headers={"User-Agent": UA}, timeout=25)
                body = resp.content
                line["http"] = resp.status_code
                reading = PARSERS[name](resp.text, today)
            for v in [reading["rate"]] + ([reading["upcoming"][1]] if reading.get("upcoming") else []):
                if v is not None and not PD.RATE_MIN <= v <= PD.RATE_MAX:
                    raise CheckError("tipo %.2f fuera de rango" % v)
            rate, eff = known(cc, note, PD.load(str(root)), today)
        except Exception as exc:  # noqa: BLE001 — sin lectura no hay renovación
            fails = int(old.get("fails") or 0) + 1
            entry.update(result="UNREADABLE", detail=str(exc)[:240], fails=fails)
            entry.update({k: old[k] for k in ("waiting_until", "seen") if old.get(k)})
            line.update(result="UNREADABLE", detail=str(exc)[:240])
            if fails >= 2:              # se consulta varias veces al día: un corte suelto no merece aviso
                ctx.fail("%s: no se pudo leer la web oficial %d veces seguidas (%s); no se renueva" % (name, fails, str(exc)[:120]))
                rc = 1
        else:
            line.update(sha256=hashlib.sha256(body).hexdigest(), read=reading["text"], official_rate=reading["rate"],
                        official_next=str(reading["next"]) if reading.get("next") else None)
            result, detail = "MATCH", None
            pending = reading.get("upcoming")       # anunciado con fecha futura: entra solo el día que toca
            move = None
            if reading["rate"] is not None and not same(reading["rate"], rate):
                start = reading.get("effective") or max([d for d in days if d <= today and (today - d).days <= NORMAL_DAYS] or [today])
                move = (max(start, eff + timedelta(days=1)), reading["rate"])
            for eff_new, new in [x for x in (move, pending) if x]:
                base = rate
                seen = old.get("seen") or {}
                confirmed = (seen.get("rate") is not None and same(seen["rate"], new)
                             and now - HE._utc(seen["at"]) >= CONFIRM_AFTER)
                if is_normal(base, new, today, days) or confirmed:
                    held = [d for d in days if d <= today]
                    if add_decision(root, cc, eff_new, new, max(held) if held else today, url, ctx.run_id):
                        line.setdefault("adopted", []).append({"from": base, "to": new, "effective": str(eff_new)})
                    if eff_new <= today:
                        result, detail = "CHANGED", "%.2f -> %.2f desde %s" % (base, new, eff_new)
                        rate, eff = new, eff_new
                else:
                    first = seen["at"] if seen.get("rate") is not None and same(seen["rate"], new) else iso(now)
                    entry["seen"] = {"rate": new, "at": first}
                    if (eff_new, new) == move:
                        result, detail = "CONFIRMING", "lee %.2f y teníamos %.2f: se confirma en la próxima consulta" % (new, base)
            obs = reading.get("obs")
            recent = [d for d in days if d <= today and (obs <= d if obs else d == today and now.hour < DECISION_HOUR_UTC)
                      and (today - d).days <= WAIT_DAYS]
            if result == "MATCH" and reading["rate"] is None:
                result, detail = "ANNOUNCED", "la web ya muestra %.2f desde %s" % (pending[1], pending[0])
            if result == "MATCH" and recent:
                result, detail = "WAIT_DECISION", "la fuente todavía no puede reflejar la reunión del %s" % max(recent)
                entry["waiting_until"] = iso(datetime(*max(recent).timetuple()[:3], tzinfo=timezone.utc) + timedelta(days=WAIT_DAYS))
            if result == "CONFIRMING":
                entry["expires_at"] = iso(now) if entry["expires_at"] else None      # deja de estar en verde
                entry["waiting_until"] = iso(now + timedelta(days=2))
            if result in ("MATCH", "CHANGED"):
                rep = apply_to_series(ctx, root, name, cc, rate, eff, today)
                if rep is not None:
                    line["series"] = rep.get("status")
                caps = [now + timedelta(days=MAX_DAYS)]
                if obs:                 # dato con fecha propia: los 7 días cuentan desde ese dato
                    caps.append(datetime(obs.year, obs.month, obs.day, tzinfo=timezone.utc) + timedelta(days=MAX_DAYS + 1))
                ahead = [d for d in days if d > today]
                if reading.get("next") and reading["next"] > today:
                    if ahead and reading["next"] not in ahead[:1]:
                        ctx.degraded("%s: la web oficial anuncia la próxima reunión el %s y nuestro calendario el %s"
                                     % (name, reading["next"], min(ahead)))
                    ahead.append(reading["next"])
                if ahead:
                    d0 = min(ahead)
                    caps.append(datetime(d0.year, d0.month, d0.day, tzinfo=timezone.utc))
                entry.update(source=url, rate=rate, effective_on_or_before=str(eff), verified_at=iso(now),
                             expires_at=iso(min(caps)), read=reading["text"], sha256=line["sha256"])
                line["expires_at"] = entry["expires_at"]
            entry["result"] = line["result"] = result
            if detail:
                entry["detail"] = line["detail"] = detail
        checks[name] = entry
        lines.append(line)
        print("[%s] %s: %s %s" % (JOB, name, entry["result"], entry.get("detail") or entry.get("read") or ""))
    S.write_atomic(str(root / STATE_REL), json.dumps(
        {"schema": SCHEMA, "generated_utc": iso(now),
         "note": "Última lectura de la web oficial de cada banco (órdenes de Sander 25-dic-2026). Si es más nueva que "
                 "sources/policy_evidence.json, manda: los cambios de tipo entran sin aprobación.",
         "checks": checks}, ensure_ascii=False, indent=1, sort_keys=True).encode("utf-8") + b"\n")
    with open(root / LOG_REL, "a", encoding="utf-8") as fh:
        for x in lines:
            fh.write(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n")
    return ctx.finish(rc)


if __name__ == "__main__":
    sys.exit(run(intraday="--intraday" in sys.argv[1:]))
