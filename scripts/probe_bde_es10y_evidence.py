#!/usr/bin/env python3
"""probe_bde_es10y_evidence.py — evidencia externa del BdE para ES_10Y_DAILY.csv (24-dic-2026).

El escritor es el job del VPS (sovereign_10y_*), que no deja constancia en el repo cuando el Banco de España todavía
no ha publicado. Sin esa constancia, un día sin dato nuevo salía como «sin ejecución registrada» (avería).
Esta sonda descarga el MISMO CSV (ti_1_3), apunta la última fecha que trae y NO escribe la serie.
Si el BdE no trae nada más nuevo, freshness puede decir CONSULTADA_SIN_NOVEDAD. Fallo de red: rc 1, sin evidencia.
"""
from __future__ import annotations

import hashlib
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_sovereign_10y_daily as F  # noqa: E402
from g8common import ingest as ING  # noqa: E402
from probe_boc_valet_evidence import append_evidence, repo_dates  # noqa: E402

JOB = "probe_bde_es10y_evidence"


def run(root=None):
    root = root or ING.ROOT
    ctx = ING.Ingest(JOB, root=root, budget_s=90)
    fname = F.ES_FILE
    try:
        resp = ctx.requests(provider="bde").get(F.ES_URL, headers=F.UA, timeout=30)
        series, _ = F.parse_es_csv(resp.content)
        if not series:
            raise ValueError("ti_1_3 sin observaciones de %s" % F.ES_CODE)
    except Exception as exc:  # noqa: BLE001 — el fallo queda ruidoso en el registro
        ctx.fail("BdE %s: %s" % (F.ES_CODE, exc))
        ctx.files[fname] = {"file": fname, "status": "INVALID", "detail": str(exc)[:200], "written": False}
        return ctx.finish(1)
    src_max = max(series)
    published = repo_dates(os.path.join(root, "data", fname))
    repo_max = max(published) if published else None
    append_evidence(root, {
        "download_id": "%s:%s" % (ctx.run_id, hashlib.sha256(resp.content).hexdigest()[:12]),
        "run_id": ctx.run_id, "job": JOB, "file": fname,
        "query_utc": datetime.fromtimestamp(ctx.now(), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "query_utc_meaning": "instante de la consulta de evidencia; no publica %s" % fname,
        "ok": True, "src_max": src_max, "repo_max_before": repo_max, "status": "NOOP", "wrote": False,
        "obs": [{"date": d, "kind": "new", "accepted": False} for d in sorted(series) if repo_max is None or d > repo_max],
        "obs_complete": True, "obs_truncated": False,
        "responses": [{"url": F.ES_URL, "status": resp.status_code}],
    }, fname)
    ctx.files[fname] = {"file": fname, "status": "NOOP", "src_max": src_max, "written": False,
                        "detail": "evidencia BdE; CSV intacto (último repo %s, BdE %s)" % (repo_max, src_max)}
    print("BdE %s último %s · repo %s" % (F.ES_CODE, src_max, repo_max))
    return ctx.finish(0)


if __name__ == "__main__":
    sys.exit(run())
