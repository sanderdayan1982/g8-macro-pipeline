#!/usr/bin/env python3
"""policy_daily_check.py — comprobación DIARIA de los cinco tipos oficiales (orden de Sander, 25-dic-2026).

Orden literal: «El sistema mira cada día la web oficial de cada banco y compara el tipo con el nuestro. Si coincide,
la nota se renueva sola, con la prueba guardada. Si no coincide o la web no responde, no renueva nada y te avisa.»

Qué lee (siempre el banco central, nunca un tercero):
  GB  página «Interest rates and Bank Rate» del BoE        tipo + próxima reunión
  JP  portada en inglés del BoJ                            Complementary Deposit Facility + próxima reunión
  CH  RSS de tipos del SNB                                 SNBLZ (SNB policy rate) con su fecha
  AU  página «Cash Rate Target» de la RBA                  fila vigente de la tabla
  NZ  libro B2 del RBNZ que ya publica el VPS (data/NZD_OCR_RBNZ.csv). La página del RBNZ devuelve 403 a los
      programas: se respeta ese bloqueo y NO se intenta rodear.

Qué escribe:
  data/_ingest/policy_check.json        último resultado por banco (lo lee health_monitor)
  data/_ingest/policy_check_log.jsonl   una línea por banco y consulta: URL, HTTP, sha256, texto leído, tipo
Qué NO toca nunca: sources/policy_evidence.json (tipo, fecha efectiva, próxima reunión: siguen siendo del dueño),
ni las series data/*_POLICY.csv. Una renovación solo vale mientras el tipo de la nota siga siendo el que se comprobó.

Límites: la verificación dura como máximo 7 días y nunca pasa de la próxima reunión. En un día de decisión no se
renueva antes de las 21:00 UTC: a esa hora los cinco bancos ya la han publicado.
"""
from __future__ import annotations

import hashlib
import html
import json
import math
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import health_evidence as HE  # noqa: E402
from g8common import cb_direct as CB  # noqa: E402
from g8common import ingest as ING  # noqa: E402
from g8common import schedule as SC  # noqa: E402
from g8common import series as S  # noqa: E402

JOB = "policy_daily_check"
SCHEMA = "G8_POLICY_CHECK/1"
STATE_REL = os.path.join("data", "_ingest", "policy_check.json")
LOG_REL = os.path.join("data", "_ingest", "policy_check_log.jsonl")
UA = "g8-macro-pipeline/1.0 (https://github.com/sanderdayan1982/g8-macro-pipeline)"
MAX_DAYS = 7
DECISION_HOUR_UTC = 21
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
    if _day(m.group(2), "%B %d, %Y") > today:
        raise CheckError("BoJ: el tipo mostrado aún no es efectivo (%s)" % m.group(2))
    nxt = None
    n = re.search(r"Next Monetary Policy Meeting Date\s*([A-Z][a-z]+) \d{1,2} and (?:([A-Z][a-z]+) )?(\d{1,2}), (\d{4})", t)
    if n:
        nxt = _day("%s %s, %s" % (n.group(2) or n.group(1), n.group(3), n.group(4)), "%B %d, %Y")
    return {"rate": float(m.group(1)), "next": nxt, "text": (m.group(0) + (" · " + n.group(0) if n else ""))[:240]}


def parse_snb(text, today):
    rows = re.findall(r"<title>\s*CH: " + NUM + r" SNBLZ (\d{4}-\d{2}-\d{2}) SNB", text or "")
    if not rows:
        raise CheckError("SNB: el RSS no trae SNBLZ (policy rate)")
    d, v = max((date.fromisoformat(x[1]), float(x[0])) for x in rows)
    if d > today or (today - d).days > MAX_DAYS:
        raise CheckError("SNB: último SNBLZ del %s, fuera de plazo" % d)
    return {"rate": v, "next": None, "obs": d, "text": "SNBLZ %.2f · %s" % (v, d)}


def parse_rba(text, today):
    t = plain(text)
    rows = re.findall(r"(\d{1,2} [A-Z][a-z]{2} \d{4}) ([+-]?\d+\.\d{2}) (\d{1,2}\.\d{2})(?!\d)", t)
    rows = sorted((_day(d, "%d %b %Y"), float(v), "%s %s %s" % (d, c, v)) for d, c, v in rows)
    rows = [r for r in rows if r[0] <= today]
    if not rows:
        raise CheckError("RBA: la tabla del Cash Rate Target no se puede leer")
    return {"rate": rows[-1][1], "next": None, "text": rows[-1][2]}


PARSERS = {"GB_POLICY.csv": parse_boe, "JP_POLICY.csv": parse_boj, "CH_POLICY.csv": parse_snb, "AU_POLICY.csv": parse_rba}


def read_nz(root, today):
    body = (root / "data" / CB.NZ_RBNZ_FILE).read_bytes()
    rows, state, warns = CB.read_rbnz_ocr(body.decode("utf-8"), today, SC.load_calendars(str(root)))
    d = datetime.strptime(rows[-1][0], "%Y%m%d").date()
    if state != "fresh" or (today - d).days > MAX_DAYS:
        raise CheckError("RBNZ: la tabla oficial B2 va tarde (último %s)%s" % (d, " · " + "; ".join(warns) if warns else ""))
    return {"rate": rows[-1][1], "next": None, "obs": d, "text": "B2 INM.DP1.N %.2f · %s" % (rows[-1][1], d)}, body


def compare(root, name, evidence, reading, now):
    """→ None si coincide todo; texto del desacuerdo si no."""
    ours = HE.rate_rows(root / "data" / name, now.date())
    rate = float(evidence["rate"])

    def same(a, b):
        return math.isclose(a, b, abs_tol=1e-8, rel_tol=0)
    if not same(reading["rate"], rate):
        return "la web oficial dice %.2f %% y nuestra nota %.2f %%" % (reading["rate"], rate)
    if not ours or not same(ours[-1][1], rate):
        return "la serie publicada dice %s y la web oficial %.2f %%" % (
            "%.2f %%" % ours[-1][1] if ours else "(vacía)", reading["rate"])
    if reading.get("next"):
        days = HE._calendar_dates(root, HE.POLICY_CB[name]) or []
        ahead = [d for d in days if d >= now.date()]
        if ahead and reading["next"] not in ahead[:2]:
            return "la web oficial anuncia la próxima reunión el %s y nuestro calendario el %s" % (reading["next"], min(ahead))
    return None


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def run(root=None):
    root = Path(root or ING.ROOT)
    ctx = ING.Ingest(JOB, root=str(root), budget_s=100)
    now = datetime.fromtimestamp(ctx.now(), tz=timezone.utc).replace(microsecond=0)
    policies = json.loads((root / "sources" / "policy_evidence.json").read_text(encoding="utf-8"))["policies"]
    prev = HE.read_json(root / STATE_REL).get("checks") or {}
    checks, lines, rc = {}, [], 0
    for name in sorted(policies):
        ev, url = policies[name], URLS.get(name)
        last = {k: prev.get(name, {}).get(k) for k in ("rate", "effective_on_or_before", "verified_at", "expires_at", "source")}
        entry = dict(last, checked_at=iso(now), url=url)
        line = {"checked_at": iso(now), "run_id": ctx.run_id, "file": name, "url": url}
        days = HE._calendar_dates(root, HE.POLICY_CB[name]) or []
        try:
            if name == "NZD_OCR.csv":
                reading, body = read_nz(root, now.date())
                line["via"] = "data/%s (libro B2 oficial del RBNZ, descargado por el VPS)" % CB.NZ_RBNZ_FILE
            else:
                resp = ctx.requests(provider=PROVIDER[name]).get(url, headers={"User-Agent": UA}, timeout=25)
                body = resp.content
                line["http"] = resp.status_code
                reading = PARSERS[name](resp.text, now.date())
            line.update(sha256=hashlib.sha256(body).hexdigest(), read=reading["text"], official_rate=reading["rate"],
                        official_next=str(reading["next"]) if reading.get("next") else None)
            problem = compare(root, name, ev, reading, now)
        except Exception as exc:  # noqa: BLE001 — cualquier fallo de lectura = no renovar y avisar
            line.update(result="UNREADABLE", detail=str(exc)[:240])
            entry.update(result="UNREADABLE", detail=str(exc)[:240])
            until = "la verificación anterior sigue valiendo hasta su caducidad"
            ctx.fail("%s: no se pudo comprobar en la web oficial (%s); no se renueva; %s" % (name, str(exc)[:120], until))
            rc = 1
        else:
            if problem:
                # Un desacuerdo anula también la renovación automática anterior: no puede quedar en verde.
                entry = {"checked_at": iso(now), "url": url, "result": "MISMATCH", "detail": problem,
                         "rate": float(ev["rate"]), "effective_on_or_before": ev["effective_on_or_before"]}
                line.update(result="MISMATCH", detail=problem)
                ctx.fail("%s: %s; no se renueva: revisar la última decisión" % (name, problem))
                rc = 1
            elif now.date() in days and now.hour < DECISION_HOUR_UTC:
                line.update(result="WAIT_DECISION")
                entry.update(result="WAIT_DECISION", detail="día de decisión: se comprueba después de las 21:00 UTC")
            else:
                caps = [now + timedelta(days=MAX_DAYS)]
                if reading.get("obs"):          # dato con fecha propia: los 7 días cuentan desde ese dato
                    o = reading["obs"]
                    caps.append(datetime(o.year, o.month, o.day, tzinfo=timezone.utc) + timedelta(days=MAX_DAYS + 1))
                ahead = [d for d in days if d > now.date()]
                if ahead:
                    d0 = min(ahead)
                    caps.append(datetime(d0.year, d0.month, d0.day, tzinfo=timezone.utc))
                entry = {"checked_at": iso(now), "url": url, "source": url, "result": "MATCH", "rate": float(ev["rate"]),
                         "effective_on_or_before": ev["effective_on_or_before"], "verified_at": iso(now),
                         "expires_at": iso(min(caps)), "read": reading["text"], "sha256": line["sha256"]}
                line.update(result="MATCH", expires_at=entry["expires_at"])
        checks[name] = entry
        lines.append(line)
        print("[%s] %s: %s %s" % (JOB, name, entry["result"], entry.get("read") or entry.get("detail") or ""))
    S.write_atomic(str(root / STATE_REL), json.dumps(
        {"schema": SCHEMA, "generated_utc": iso(now),
         "note": "Comprobación automática contra la web oficial de cada banco (orden de Sander 25-dic-2026). Solo renueva "
                 "la vigencia; el tipo y la fecha efectiva mandan desde sources/policy_evidence.json.",
         "checks": checks}, ensure_ascii=False, indent=1, sort_keys=True).encode("utf-8") + b"\n")
    with open(root / LOG_REL, "a", encoding="utf-8") as fh:
        for x in lines:
            fh.write(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n")
    return ctx.finish(rc)


if __name__ == "__main__":
    sys.exit(run())
