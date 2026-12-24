#!/usr/bin/env python3
"""probe_boc_valet_evidence.py — evidencia externa de BoC Valet para CAD_NOM_2Y.csv y RY_G8_CAD.csv.

p21dic0500: se amplía a RY_G8_CAD.csv, que genera real_yields_g8.build_cad con el grupo Valet
bond_yields_benchmark (BD.CDN.LONG.DQ.YLD y BD.CDN.RRB.DQ.YLD, fechas comunes a ambas series).
La sonda consulta ese mismo grupo y registra data/_ingest/evidence/RY_G8_CAD.csv.jsonl sin escribir
RY_G8_CAD.csv. Cada fichero se consulta y registra por separado; si una consulta falla, rc 1.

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
RY_FNAME = "RY_G8_CAD.csv"
RY_SERIES = ("BD.CDN.10YR.DQ.YLD", "BD.CDN.LONG.DQ.YLD", "BD.CDN.RRB.DQ.YLD")
RY_VALET_URL = (
    "https://www.bankofcanada.ca/valet/observations/group/bond_yields_benchmark/csv?recent=30"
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


def parse_valet_csv_common(text, series):
    """Fechas ISO en las que TODAS las series indicadas traen valor (como el inner join de real_yields)."""
    if not text or "OBSERVATIONS" not in text:
        raise ValueError("BoC Valet: respuesta vacía o sin sección OBSERVATIONS")
    lines = text.splitlines()
    obs_idx = next((i for i, ln in enumerate(lines) if ln.strip().strip('"') == "OBSERVATIONS"), None)
    if obs_idx is None or obs_idx + 1 >= len(lines):
        raise ValueError("BoC Valet: sección OBSERVATIONS ausente o vacía")
    reader = csv.DictReader(io.StringIO(chr(10).join(lines[obs_idx + 1 :])))
    fields = reader.fieldnames or []
    if "date" not in fields:
        raise ValueError("BoC Valet: falta la columna date")
    for sid in series:
        if sid not in fields:
            raise ValueError("BoC Valet: falta la serie %s" % sid)
    out = []
    for row in reader:
        date_str = (row.get("date") or "").strip()
        vals = [(row.get(sid) or "").strip() for sid in series]
        if not date_str or not all(vals):
            continue
        datetime.strptime(date_str, "%Y-%m-%d")
        for v in vals:
            float(v)
        out.append(date_str)
    if not out:
        raise ValueError("BoC Valet: ninguna fecha con valor en todas las series %s" % ",".join(series))
    return sorted(out)


def _iso(d):
    d = d.strip()[:10]
    if len(d) == 8 and d.isdigit():  # RY_G8_*.csv usa DATE=YYYYMMDD
        return "%s-%s-%s" % (d[:4], d[4:6], d[6:8])
    return d


def repo_dates(path):
    if not os.path.isfile(path):
        return []
    out = []
    with open(path, encoding="utf-8") as fh:
        body = [ln for ln in fh if ln.strip() and not ln.lstrip().startswith("#")]  # cabecera de calidad RY_G8
    for row in csv.DictReader(body):
            d = (row.get("Date") or row.get("DATE") or "").strip()
            if d:
                out.append(_iso(d))
    return out


def append_evidence(root, line, fname=None):
    path = os.path.join(root, ING.EVIDENCE_DIR, (fname or FNAME) + ".jsonl")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    download_id = line["download_id"]
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            if any('"download_id": "%s"' % download_id in existing for existing in fh):
                return path
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(line, ensure_ascii=False, sort_keys=True) + "\n")
    return path


def probe_one(root, fname, series_label, url, parser, ctx=None, last=True):
    """Consulta Valet para `fname` y registra su evidencia. Devuelve rc (0 ok, 1 fallo). Nunca escribe el CSV.

    ctx compartido: varias consultas del mismo job en un solo registro latest (files con todos los ficheros).
    last=False: no cierra el registro todavía."""
    ctx = ctx or ING.Ingest(JOB, root=root, budget_s=90)
    csv_path = os.path.join(root, "data", fname)
    before = None
    if os.path.isfile(csv_path):
        with open(csv_path, "rb") as fh:
            before = fh.read()

    def unchanged():
        if before is not None and os.path.isfile(csv_path):
            with open(csv_path, "rb") as fh:
                if fh.read() != before:
                    raise RuntimeError("la sonda no debe modificar %s" % fname)

    try:
        resp = ctx.requests(provider="boc").get(url, headers={"User-Agent": UA, "Accept": "text/csv"}, timeout=30)
        dates = parser(resp.text)
    except Exception as exc:  # noqa: BLE001 — el fallo queda ruidoso en el registro
        ctx.fail("BoC Valet %s: %s" % (series_label, exc))
        ctx.files[fname] = {"file": fname, "status": "INVALID", "detail": str(exc)[:200], "written": False}
        unchanged()
        return ctx.finish(1) if last else 1

    src_max = dates[-1]
    published = repo_dates(csv_path)
    repo_max = max(published) if published else None
    new_dates = [d for d in dates if repo_max is None or d > repo_max]
    query_utc = datetime.fromtimestamp(ctx.now(), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    body_hash = hashlib.sha256(resp.content).hexdigest()[:12]
    download_id = "%s:%s" % (ctx.run_id, body_hash)
    ok_req = [x for x in ctx.requests_log if x.get("cls") == "OK"]
    line = {
        "download_id": download_id,
        "run_id": ctx.run_id,
        "job": JOB,
        "file": fname,
        "query_utc": query_utc,
        "query_utc_meaning": "instante de la consulta Valet de evidencia; no publica %s" % fname,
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
    append_evidence(root, line, fname)
    ctx.files[fname] = {
        "file": fname,
        "status": "NOOP",
        "src_max": src_max,
        "written": False,
        "detail": "evidencia Valet; CSV intacto (último repo %s, Valet %s)" % (repo_max, src_max),
    }
    unchanged()
    print("Valet %s último %s · repo %s · evidencia %s" % (series_label, src_max, repo_max, fname))
    return ctx.finish(0) if last else 0


def run(root=None, url=VALET_URL, ry_url=RY_VALET_URL):
    root = root or ING.ROOT
    ctx = ING.Ingest(JOB, root=root, budget_s=150)
    rc_cad = probe_one(root, FNAME, SERIES, url, lambda t: [d for d, _ in parse_valet_csv(t)], ctx=ctx, last=False)
    rc_ry = probe_one(root, RY_FNAME, "+".join(RY_SERIES), ry_url,
                      lambda t: parse_valet_csv_common(t, RY_SERIES), ctx=ctx, last=False)
    return ctx.finish(1 if (rc_cad or rc_ry) else 0)


def main():
    return run()


if __name__ == "__main__":
    sys.exit(main())
