#!/usr/bin/env python3
"""probe_boc_valet_evidence.py — evidencia externa de BoC Valet para CAD_NOM_2Y.csv.

acm_g8.py (motor congelado) descarga Valet y hace el side-write persist_extra, pero no deja
línea en data/_ingest/evidence/CAD_NOM_2Y.csv.jsonl. Sin esa consulta registrada, un atraso
porque la fuente aún no publicó sale como EJECUTADA_SIN_DESCARGA_DEL_FICHERO.

Esta sonda:
  · consulta el mismo serie Valet BD.CDN.2YR.DQ.YLD;
  · registra la evidencia F3 (src_max = última fecha de LA RESPUESTA, nunca del CSV ni de un ffill);
  · NO escribe ni rellena CAD_NOM_2Y.csv (el escritor sigue siendo acm_g8.persist_extra);
  · si Valet responde bien y no trae observación más nueva, freshness puede etiquetar
    CONSULTADA_SIN_NOVEDAD.

Fallo de red o respuesta inválida: rc 1, sin evidencia ok=true.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from g8common import ingest as ING  # noqa: E402

SERIES = "BD.CDN.2YR.DQ.YLD"
FNAME = "CAD_NOM_2Y.csv"
VALET_URL = (
    "https://www.bankofcanada.ca/valet/observations/%s/csv?recent=30" % SERIES
)
JOB = "probe_boc_valet_evidence"
UA = "g8-macro-pipeline/1.0 (https://github.com/sanderdayan1982/g8-macro-pipeline)"


def parse_valet_csv(text):
    """Devuelve [(fecha ISO, valor)] ordenadas. Fechas solo las que trae la respuesta."""
    if not text or "OBSERVATIONS" not in text:
        raise ValueError("BoC Valet: respuesta vacía o sin sección OBSERVATIONS")
    lines = text.splitlines()
    obs_idx = next((i for i, ln in enumerate(lines) if ln.strip().strip('"') == "OBSERVATIONS"), None)
    if obs_idx is None or obs_idx + 1 >= len(lines):
        raise ValueError("BoC Valet: sección OBSERVATIONS ausente o vacía")
    reader = csv.DictReader(io.StringIO("\n".join(lines[obs_idx + 1 :])))
    if not reader.fieldnames or "date" not in reader.fieldnames:
        raise ValueError("BoC Valet: falta la columna date")
    if SERIES not in reader.fieldnames:
        raise ValueError("BoC Valet: falta la serie %s" % SERIES)
    rows = []
    for row in reader:
        date_str = (row.get("date") or "").strip()
        value_str = (row.get(SERIES) or "").strip()
        if not date_str or not value_str:
            continue
        datetime.strptime(date_str, "%Y-%m-%d")
        rows.append((date_str, float(value_str)))
    if not rows:
        raise ValueError("BoC Valet: ninguna observación finita de %s" % SERIES)
    rows.sort()
    return rows


def repo_dates(path):
    if not os.path.isfile(path):
        return []
    out = []
    with open(path, encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            d = (row.get("Date") or row.get("DATE") or "").strip()
            if d:
                out.append(d[:10])
    return out


def append_evidence(root, line):
    path = os.path.join(root, ING.EVIDENCE_DIR, FNAME + ".jsonl")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    download_id = line["download_id"]
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            if any('"download_id": "%s"' % download_id in existing for existing in fh):
                return path
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(line, ensure_ascii=False, sort_keys=True) + "\n")
    return path


def run(root=None, url=VALET_URL):
    root = root or ING.ROOT
    ctx = ING.Ingest(JOB, root=root, budget_s=90)
    csv_path = os.path.join(root, "data", FNAME)
    before = None
    if os.path.isfile(csv_path):
        with open(csv_path, "rb") as fh:
            before = fh.read()
    try:
        resp = ctx.requests(provider="boc").get(url, headers={"User-Agent": UA, "Accept": "text/csv"}, timeout=30)
        rows = parse_valet_csv(resp.text)
    except Exception as exc:  # noqa: BLE001 — el fallo queda ruidoso en el registro
        ctx.fail("BoC Valet %s: %s" % (SERIES, exc))
        ctx.files[FNAME] = {"file": FNAME, "status": "INVALID", "detail": str(exc)[:200], "written": False}
        if before is not None and os.path.isfile(csv_path):
            with open(csv_path, "rb") as fh:
                if fh.read() != before:
                    raise RuntimeError("la sonda no debe modificar %s" % FNAME)
        return ctx.finish(1)

    src_max = rows[-1][0]
    published = repo_dates(csv_path)
    repo_max = max(published) if published else None
    new_dates = [d for d, _ in rows if repo_max is None or d > repo_max]
    query_utc = datetime.fromtimestamp(ctx.now(), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    body_hash = hashlib.sha256(resp.content).hexdigest()[:12]
    download_id = "%s:%s" % (ctx.run_id, body_hash)
    ok_req = [x for x in ctx.requests_log if x.get("cls") == "OK"]
    line = {
        "download_id": download_id,
        "run_id": ctx.run_id,
        "job": JOB,
        "file": FNAME,
        "query_utc": query_utc,
        "query_utc_meaning": "instante de la consulta Valet de evidencia; no publica CAD_NOM_2Y.csv",
        "ok": True,
        "src_max": src_max,
        "repo_max_before": repo_max,
        "status": "NOOP",
        "wrote": False,
        "obs": [{"date": d, "kind": "new", "accepted": False} for d in new_dates],
        "obs_complete": True,
        "obs_truncated": False,
        "responses": [
            {
                "url": url,
                "status": resp.status_code,
                "date": (ok_req[-1].get("date_header") if ok_req else None),
                "last_modified": (ok_req[-1].get("last_modified") if ok_req else None),
                "meaning": "metadatos HTTP del recurso; no son la hora de publicación de cada fila",
            }
        ],
    }
    append_evidence(root, line)
    ctx.files[FNAME] = {
        "file": FNAME,
        "status": "NOOP",
        "src_max": src_max,
        "written": False,
        "detail": "evidencia Valet; CSV intacto (último repo %s, Valet %s)" % (repo_max, src_max),
    }
    if before is not None:
        with open(csv_path, "rb") as fh:
            if fh.read() != before:
                raise RuntimeError("la sonda no debe modificar %s" % FNAME)
    print("Valet %s último %s · repo %s · evidencia %s" % (SERIES, src_max, repo_max, FNAME))
    return ctx.finish(0)


def main():
    return run()


if __name__ == "__main__":
    sys.exit(main())
