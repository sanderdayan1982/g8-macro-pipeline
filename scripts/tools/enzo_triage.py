#!/usr/bin/env python3
"""enzo_triage.py — qué hacer con cada incidencia, en una línea. Solo lee; no descarga, no escribe y no relanza nada.

Orden de Sander 24-dic-2026: «VE CREANDO UNA GUIA DE REPARACION PARA MI BOT ENZO ENGINEER PARA QUE NO FALLE TANTO».
Guía completa: docs/GUIA_REPARACION_ENZO.md

Uso:  python3 scripts/tools/enzo_triage.py [--json]

Acciones: DEJAR (no hay avería) · ESPERAR (se cierra en la próxima pasada) · RELANZAR · DESDE_VPS (la web bloquea a
GitHub) · ARREGLAR (código o formato). La separación TO CHECK / WAITING / RETRY es la misma que docs/js/health.js.
"""
import argparse
import glob
import json
import os
import sys
from datetime import date, timedelta

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
ON_TIME = {"CURRENT", "NO_PUBLICATION", "PENDING_TIME_UNKNOWN", "DUE", "NOT_MONITORED"}
MILD = {"LAST_FETCH_FAILED", "EXTERNAL_INPUTS_UNVERSIONED", "INPUT_VERSION_UNKNOWN", "RULE_PROVISIONAL"}
SKIPPED_RC = 3      # g8step: no se ejecutó porque la pasada agotó su tiempo
ORDER = ("ARREGLAR", "DESDE_VPS", "RELANZAR", "ESPERAR", "DEJAR")


def load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def is_retry(x):
    """Dato en su fecha y solo falló el último intento."""
    flags = x.get("flags") or []
    behind = bool(x.get("expected_obs")) and str(x.get("have_max") or "") < str(x["expected_obs"])
    return "LAST_FETCH_FAILED" in flags and set(flags) <= MILD and x.get("state") in ON_TIME and not behind


def weekdays(a, b):
    try:
        d, end = date.fromisoformat(a), date.fromisoformat(b)
    except (TypeError, ValueError):
        return 99
    n = 0
    while d < end and n < 99:
        d += timedelta(days=1)
        n += d.weekday() < 5
    return n


def is_waiting(x):
    """La fuente oficial no lo ha publicado (misma regla que isWaiting en docs/js/health.js): hueco declarado, o UN día
    hábil que falta después de haberlo pedido a su hora. Dos días, una descarga fallida o causa desconocida: se revisa."""
    if "LAST_FETCH_FAILED" in (x.get("flags") or []):
        return False
    if x.get("status") == "SOURCE_GAP":
        return True
    return (x.get("state") == "OVERDUE" and x.get("cause") == "CONSULTADA_SIN_NOVEDAD"
            and weekdays(x.get("have_max"), x.get("expected_obs")) == 1)


def fetch_index(data):
    """fichero → (descargador, clase del último fallo o None). La clase solo cuenta si el descargador acabó mal."""
    out = {}
    for p in sorted(glob.glob(os.path.join(data, "_ingest", "latest", "*.json"))):
        d = load(p)
        files = d.get("files")
        if not isinstance(files, dict):
            continue
        bad = [r.get("cls") for r in d.get("requests") or [] if str(r.get("cls") or "").startswith("FAIL_")]
        for f in files:
            if d.get("rc") or f not in out:
                out[f] = (d.get("job") or os.path.basename(p), (bad[-1] if bad else "SIN_CLASE") if d.get("rc") else None)
    return out


def waits_for_source(x, feeds):
    """ACM al día con su curva 10Y y la fuente de esa curva aún no ha publicado (AUD: RBA semanal)."""
    f = x.get("file") or ""
    curve = feeds.get(f.replace("ACM_G8_", "RY_G8_")) if f.startswith("ACM_G8_") else None
    return bool(curve and curve.get("state") == "NO_PUBLICATION" and curve.get("have_max")
                and str(x.get("have_max") or "") >= str(curve["have_max"]))


def decide(x, gaps, fetchers, feeds=None):
    f, state = x.get("file") or "?", x.get("state")
    if is_retry(x):
        return "DEJAR", "dato en su fecha (%s); solo falló el último intento" % x.get("have_max")
    if x.get("status") == "SOURCE_GAP" or f in gaps:
        return "DEJAR", "la fuente oficial no publica ese punto; se cierra sola cuando vuelva"
    if f == "ACM_G8_GBP.csv" and "GBP_BILL_6M.csv" in gaps:
        return "DEJAR", "el ACM de GBP necesita el punto 0.5Y que el BoE no publica; la página muestra EST"
    if waits_for_source(x, feeds or {}):
        return "DEJAR", "llega hasta donde publica su curva oficial (%s); espera la próxima publicación" % x.get("have_max")
    if is_waiting(x):
        return "ESPERAR", "se pidió a su hora y la fuente aún no lo tenía (último %s); si mañana falta otro día, RELANZAR" % x.get("have_max")
    job, cls = fetchers.get(f, (None, None))
    if cls == "FAIL_ACCESS":
        return "DESDE_VPS", "%s: 403, la web bloquea a GitHub; usar el respaldo oficial o el VPS, no tocar el lector" % job
    if cls == "FAIL_TRANSIENT":
        return "RELANZAR", "%s: web oficial lenta o caída; relanzar una vez y dejarlo a la siguiente pasada" % job
    if cls:
        return "ARREGLAR", "%s: %s; abrir la fuente y mirar formato, URL o serie" % (job, cls)
    if state == "BEHIND_INPUTS":
        return "ESPERAR", "el cálculo va detrás de sus insumos; lo cierra la pasada LATE. Si mañana sigue: RELANZAR LATE"
    if state in ("SCHEMA_INVALID", "MISSING") or x.get("status") == "MISSING":
        return "ARREGLAR", "fichero ausente o mal formado"
    if x.get("cause") == "SIN_PASADA_PROGRAMADA":
        return "ESPERAR", "ya publicado; entra en la próxima pasada"
    return "RELANZAR", "atrasado (último %s, esperado %s); si tras relanzar sigue igual, abrir la fuente" % (
        x.get("have_max"), x.get("expected_obs"))


def causes(data):
    """Pasos que rompieron una pasada y cuántos se quedaron sin ejecutar por falta de tiempo."""
    out = []
    for p in sorted(glob.glob(os.path.join(data, "_ingest", "latest", "*__job_*.json"))):
        d = load(p)
        steps = [s for s in d.get("steps") or [] if isinstance(s, dict)]
        broken = [s.get("name") for s in steps if s.get("rc") and s["rc"] != SKIPPED_RC]
        skipped = [s.get("name") for s in steps if s.get("rc") == SKIPPED_RC]
        kept = sorted({"%s (%s)" % (r.get("file"), r.get("reason")) for r in d.get("restored") or [] if isinstance(r, dict)})
        if broken or skipped or kept:
            slow = max(steps, key=lambda s: s.get("secs") or 0) if steps else {}
            out.append({"job": d.get("job"), "run_id": d.get("run_id"), "broken": broken, "skipped": skipped,
                        "restored": kept, "slowest": "%s %.0f s" % (slow.get("name"), slow.get("secs") or 0)})
    return out


def build(data):
    health = load(os.path.join(data, "_ingest", "health.json"))
    gaps = {g.get("file") for g in health.get("source_gaps") or []}
    feeds = {x.get("file"): x for x in health.get("feeds") or []}
    fetchers = fetch_index(data)
    rows = []
    for x in health.get("issues") or []:
        action, why = decide(x, gaps, fetchers, feeds)
        rows.append({"file": x.get("file"), "action": action, "why": why})
    rows.sort(key=lambda r: (ORDER.index(r["action"]), str(r["file"])))
    return {"generated_utc": health.get("generated_utc"), "issues": rows, "passes": causes(data)}


def text(doc):
    if not doc["generated_utc"]:
        return "health.json ausente o ilegible: ejecuta health_monitor.py antes de decidir nada."
    work = [r for r in doc["issues"] if r["action"] != "DEJAR"]
    out = ["TRIAGE · salud del %s · %d con acción · %d sin avería" % (
        doc["generated_utc"], len(work), len(doc["issues"]) - len(work))]
    out += ["%-9s %s — %s" % (r["action"], r["file"], r["why"]) for r in doc["issues"]]
    if doc["passes"]:
        out += ["", "CAUSA PRIMERO (arregla el paso roto; los no ejecutados son consecuencia):"]
        for p in doc["passes"]:
            out.append("%s run %s · roto: %s · no ejecutados: %d · más lento: %s%s" % (
                p["job"], p["run_id"], ", ".join(p["broken"]) or "ninguno", len(p["skipped"]), p["slowest"],
                " · se conservó el anterior: " + "; ".join(p["restored"]) if p["restored"] else ""))
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=os.path.join(ROOT, "data"))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    doc = build(a.data_dir)
    print(json.dumps(doc, ensure_ascii=False, indent=1) if a.json else text(doc))
    return 0 if doc["generated_utc"] else 1


if __name__ == "__main__":
    sys.exit(main())
