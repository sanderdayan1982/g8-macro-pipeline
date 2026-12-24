#!/usr/bin/env python3
"""Operational health by publication calendar, plus final-session liveness.

No model/threshold changes. Unknown schedules remain UNKNOWN. Registry budgets
remain an additional guard; no holiday in another currency can make a feed fresh.
The report and alert ledger are separate from macro signals and their state.
"""
import argparse
import csv
import html
import json
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import freshness_report as F
import health_evidence as E
from fetch_chf_snb1a import CONTROL_NAME as CHF_CONTROL
from g8common import freshness as FR, schedule as SC, series, notify
from tools.finalize_session import session_due

ROOT = Path(__file__).resolve().parents[1]
BAD = set(FR.UNHEALTHY_STATES) | {"ERROR", "FINAL_MISSING", "MISSING"}
GOOD = {"CURRENT", "NO_PUBLICATION"}
VPS_STATUS_REL = "data/_ingest/vps_units_status.json"
VPS_STATUS_STALE_SEC = 6 * 3600


def read_json(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {}


def business_age(start, end, calendar, cals):
    n = 0
    while start < end:
        start += timedelta(days=1)
        n += int(SC.is_bd(cals, calendar, start))
    return n


def sla_deadline(since_iso, calendar, cals):
    """B1: límite de la espera = mismo instante del siguiente día hábil del calendario del feed."""
    if not since_iso:
        return None
    try:
        t = datetime.fromisoformat(str(since_iso).replace("Z", "+00:00"))
    except ValueError:
        return None
    if t.tzinfo is None:            # auditoría Argon B1: un ISO sin zona se interpreta como UTC (evita TypeError naive/aware)
        t = t.replace(tzinfo=timezone.utc)
    cal = {"EU": "TARGET"}.get(calendar, calendar)
    d = t.date()
    for _ in range(15):
        d += timedelta(days=1)
        if not cal or SC.is_bd(cals, cal, d):
            break
    return t + timedelta(days=(d - t.date()).days)


CB_COUNTRIES = ("US", "EA", "GB", "JP", "CH", "AU", "CA", "NZ")


def cb_calendar_items(root, now):
    path = Path(root) / "data/manual/cb_meetings.csv"
    if not path.exists():
        return [{"file": "manual/cb_meetings.csv", "status": "MISSING", "state": "MISSING", "flags": [],
                 "reason": "Falta el calendario oficial de reuniones de bancos centrales (acta A5)"}]
    with path.open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(l for l in fh if l.strip() and not l.lstrip().startswith("#")))
    today = now.date().isoformat()
    out = []
    for c in CB_COUNTRIES:
        fut = sorted(r["decision_date"] for r in rows if r.get("country") == c and (r.get("decision_date") or "") >= today)
        if fut:
            out.append({"file": "manual/cb_meetings.csv:%s" % c, "status": "CURRENT", "state": "CALENDAR_OK", "flags": [],
                        "have_max": fut[-1], "expected_obs": fut[0], "publication_frequency": "event",
                        "reason": "Próxima decisión oficial %s; última fecha publicada %s" % (fut[0], fut[-1])})
        else:
            out.append({"file": "manual/cb_meetings.csv:%s" % c, "status": "LATE", "state": "CALENDAR_EXHAUSTED", "flags": [],
                        "have_max": None, "expected_obs": None, "publication_frequency": "event",
                        "reason": "Sin decisión futura en el calendario oficial: actualizar desde la web del banco central"})
    return out


def outstanding_fetch_failure(facts, filename):
    """A newer validated publication closes an older attempt, never the reverse."""
    records = list(facts.values())
    for failed in records:
        if failed.get('rc') in (None, 0):
            continue
        failed_at = failed.get('finished_utc') or failed.get('started_utc')
        recovered = False
        for ok in records:
            published_at = ok.get('finished_utc') or ok.get('started_utc')
            output = ok.get('file') or (ok.get('files') or {}).get(filename) or {}
            if (ok.get('rc') == 0 and output.get('status') in ('PUBLISH', 'NOOP')
                    and (output.get('status') == 'NOOP' or output.get('written') is True)
                    and failed_at and published_at and published_at > failed_at):
                recovered = True
        if not recovered:
            return True
    return False



def vps_unit_items(status, now, last_cut_utc=None, require=True, stale_sec=VPS_STATUS_STALE_SEC):
    """Issues from the VPS systemd status file (t342u).

    A failing timer is an incidencia even if the published file is still CURRENT.
    Missing or stale status is itself an incidencia when *require* is True.
    FALLÓ lines at or before the previous health cut are ignored (already seen).
    Current failed units and later FALLÓ lines are deduped per unit.
    """
    items = []
    if status is None:
        if not require:
            return items
        return [{"file": "vps/units_status", "status": "MISSING", "state": "MISSING",
                 "flags": ["VPS_UNITS"], "reason": "Falta data/_ingest/vps_units_status.json (vigilancia de timers VPS)"}]
    if not isinstance(status, dict):
        if not require:
            return items
        return [{"file": "vps/units_status", "status": "ERROR", "state": "ERROR",
                 "flags": ["VPS_UNITS"], "reason": "data/_ingest/vps_units_status.json ilegible"}]
    gen = status.get("generated_utc")
    try:
        gen_dt = datetime.fromisoformat(str(gen).replace("Z", "+00:00"))
        if gen_dt.tzinfo is None:
            gen_dt = gen_dt.replace(tzinfo=timezone.utc)
        age = (now - gen_dt).total_seconds()
        if age > stale_sec:
            items.append({"file": "vps/units_status", "status": "ERROR", "state": "STALE",
                          "flags": ["VPS_UNITS"], "have_max": gen,
                          "reason": "estado de unidades VPS caducado (generated_utc=%s)" % gen})
    except (ValueError, TypeError):
        items.append({"file": "vps/units_status", "status": "ERROR", "state": "ERROR",
                      "flags": ["VPS_UNITS"],
                      "reason": "generated_utc ausente o ilegible en vps_units_status.json"})
    seen = set()
    for u in status.get("failed_units") or []:
        name = u.get("unit") if isinstance(u, dict) else str(u)
        if not name or name in seen:
            continue
        seen.add(name)
        rc = u.get("rc") if isinstance(u, dict) else None
        result = u.get("result") if isinstance(u, dict) else None
        detail = "unidad systemd en fallo"
        if result or rc is not None:
            detail += " (result=%s rc=%s)" % (result, rc)
        items.append({"file": "vps/%s" % name, "status": "ERROR", "state": "FAILED",
                      "flags": ["VPS_UNITS"],
                      "reason": detail + "; un timer que falla es una incidencia aunque el fichero esté al día"})
    for line in status.get("fallo_lines") or []:
        if not isinstance(line, dict):
            continue
        utc = line.get("utc") or ""
        unit = line.get("unit") or "unknown.service"
        if last_cut_utc and utc and utc <= last_cut_utc:
            continue
        if unit in seen:
            continue
        seen.add(unit)
        if "DIRTY_RESET" in (line.get("text") or "") or str(unit).startswith("dirty_reset:"):
            items.append({"file": "vps/%s" % unit, "status": "ERROR", "state": "DIRTY_RESET",
                          "flags": ["VPS_UNITS"], "have_max": utc,
                          "reason": "ALERTAS.log INCIDENCIA DIRTY_RESET desde el último corte (%s)" % (utc or "sin marca")})
        else:
            items.append({"file": "vps/%s" % unit, "status": "ERROR", "state": "FALLO_LOG",
                          "flags": ["VPS_UNITS"], "have_max": utc,
                          "reason": "ALERTAS.log FALLÓ desde el último corte (%s)" % (utc or "sin marca")})
    for lag in status.get("code_lag") or []:
        if not isinstance(lag, dict):
            continue
        name = lag.get("name") or "unknown"
        first = lag.get("first_diff_utc") or ""
        age = lag.get("age_sec")
        items.append({"file": "vps/code_lag:%s" % name, "status": "ERROR", "state": "CODE_LAG",
                      "flags": ["VPS_UNITS"], "have_max": first,
                      "reason": "código en ejecución distinta de origin/main más de 1 h (%s, age_sec=%s)" % (name, age)})
    return items


def load_vps_status(root):
    path = Path(root) / VPS_STATUS_REL
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"_invalid": True}


def is_counted_issue(item):
    """A freshness issue shown as an incidencia. Excluded/not-monitored feeds do not count.
    PROHIBITED (retired annual file that reappeared) remains an issue even if frequency is excluded.
    UNKNOWN is not an incidencia, except UNKNOWN_OVERDUE (t352u: still UNKNOWN past
    expected resolution + 24 h)."""
    status = item.get("status")
    flags = item.get("flags") or []
    if "UNKNOWN_OVERDUE" in flags and status == "UNKNOWN":
        return True
    if item.get("state") == "PROHIBITED":
        return status in ("LATE", "ERROR", "MISSING")
    if status == "EXCLUDED" or (
        item.get("publication_frequency") == "excluded" and item.get("state") == "NOT_MONITORED"
    ):
        return False
    return status in ("LATE", "ERROR", "MISSING", "SOURCE_GAP")   # t676u: hueco de fuente = incidencia visible


def load_freshness_outputs(root):
    path = Path(root) / "sources/freshness_outputs.csv"
    out = {}
    with path.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row.get("file"):
                out[row["file"]] = row
    return out


def load_freshness_params(root=None):
    path = Path(root or ROOT) / "sources/freshness_params.csv"
    out = {}
    if not path.is_file():
        return out
    with path.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row.get("rule_id"):
                out[row["rule_id"]] = row
    return out


def source_clock_rule(rule, rules, params, force=False):
    """For model=none / VERIFIED_SPARSE, use the source table rule of the same family.

    The cash column of RBNZ B2 is sparse; the table itself is daily. The overdue
    clock must follow that table (t360u), not a daily obligation on have_max.
    """
    rid = (rule.get("rule_id") or "").strip()
    model = ((params or {}).get(rid) or {}).get("model")
    if model != "none" and not force:
        return rule
    family = (rule.get("family") or "").strip()
    if not family:
        return rule
    candidates = []
    for r in rules or []:
        if (r.get("rule_id") or "").strip() == rid:
            continue
        if (r.get("family") or "").strip() != family:
            continue
        if (r.get("frequency") or "").strip() != "daily":
            continue
        if not (r.get("pub_local") or "").strip() or not (r.get("query_groups") or "").strip():
            continue
        candidates.append(r)
    if not candidates:
        return rule
    for r in candidates:
        if r.get("rule_id") == "NZ_B2":
            return r
    return candidates[0]


def uses_source_table_clock(rule, params, item=None):
    rid = (rule.get("rule_id") or "").strip()
    model = ((params or {}).get(rid) or {}).get("model")
    if model == "none":
        return True
    if item is not None and item.get("state") == "VERIFIED_SPARSE":
        return True
    if item is not None and item.get("status") == "UNKNOWN" and item.get("verified_download_utc"):
        # t657u (OWNER 13-dic-2026): NZ_CASH ya no es model=none (bd_offset), pero un UNKNOWN que trae el ancla
        # verified_download_utc de la descarga B2 sigue el reloj de la tabla fuente (t360u), no un reloj diario sobre have_max.
        return True
    return False


def next_source_pub_day_after(rule, cals, instant):
    """First source-table publication day strictly after instant (anchors a missed fetch)."""
    if instant is None or not (rule.get("pub_local") or "").strip():
        return None
    try:
        start = instant.date() - timedelta(days=1)
        end = start + timedelta(days=21)
        days = SC.publication_days(rule, cals, start, end)
    except (KeyError, ValueError, TypeError):
        return None
    for d in days:
        try:
            pub = SC.publication_utc(rule, cals, d)
        except (KeyError, ValueError, TypeError):
            continue
        if pub > instant:
            return d
    return None


def expected_resolution_utc(rule, passes, cals, pub_day, rules=None, outputs=None):
    """First scheduled query after the official publication instant (pub_local).

    That instant is the 'hora prevista de resolución': the first query_groups pass
    after pub_local on the publication day. The +24 h clock starts there.
    Rules without pub_local (or without a query pass after publication) have no clock.

    t357u: for a derived series the clock is the latest expected_resolution_utc
    of its inputs (freshness_outputs.inputs), so e.g. ES_DE_10Y_SPREAD can
    become UNKNOWN_OVERDUE.
    """
    if (rule.get("frequency") or "").strip() == "derived" and rules is not None and outputs is not None:
        by_file = {}
        for r in rules:
            for name in (r.get("files") or "").split(";"):
                name = name.strip()
                if name:
                    by_file[name] = r
        clocks = []
        rid = rule.get("rule_id")
        for out_name in (rule.get("files") or "").split(";"):
            out_name = out_name.strip()
            if not out_name:
                continue
            meta = outputs.get(out_name) or {}
            for inp in (meta.get("inputs") or "").split(";"):
                inp = inp.strip()
                if not inp:
                    continue
                irule = by_file.get(inp)
                if not irule or irule.get("rule_id") == rid:
                    continue
                clock = expected_resolution_utc(irule, passes, cals, pub_day, rules, outputs)
                if clock is not None:
                    clocks.append(clock)
        return max(clocks) if clocks else None
    if not (rule.get("pub_local") or "").strip() or not (rule.get("query_groups") or "").strip():
        return None
    try:
        cov = SC.coverage(rule, passes, cals, pub_day, pub_day, horizon_h=24)
    except (KeyError, ValueError, TypeError):
        return None
    if not cov or not cov[0].get("passes"):
        return None
    return cov[0]["passes"][0][0]


def mark_unknown_overdue(items, now, rules, passes, cals, outputs=None, params=None):
    """Flag UNKNOWN items still unresolved 24 h after expected_resolution_utc (t352u / t357u).

    t360u: a VERIFIED_SPARSE / model=none series uses the source table clock,
    not have_max as if the sparse column itself printed daily.
    """
    by_file = {}
    for r in rules:
        for name in (r.get("files") or "").split(";"):
            if name:
                by_file[name] = r
    if params is None:
        try:
            params = load_freshness_params()
        except (OSError, ValueError, csv.Error):
            params = {}
    overdue_after = timedelta(hours=24)
    for item in items:
        if item.get("status") != "UNKNOWN":
            continue
        rule = by_file.get(item.get("file") or "")
        if not rule:
            continue
        clock_rule = rule
        pub_day = None
        if uses_source_table_clock(rule, params, item):
            clock_rule = source_clock_rule(
                rule, rules, params,
                force=bool(item.get("verified_download_utc")),
            )
            finished = None
            raw_fin = item.get("verified_download_utc")
            if raw_fin:
                try:
                    finished = datetime.fromisoformat(str(raw_fin).replace("Z", "+00:00"))
                    if finished.tzinfo is None:
                        finished = finished.replace(tzinfo=timezone.utc)
                except ValueError:
                    finished = None
            if finished is not None:
                # Anchor to the first table publication after the last good fetch,
                # so the +24 h clock does not slide to the next business day.
                pub_day = next_source_pub_day_after(clock_rule, cals, finished)
            else:
                # Without a fetch timestamp, keep the have_max path (t352u tests).
                exp = item.get("expected_obs") or item.get("have_max")
                if exp:
                    try:
                        pub_day = date.fromisoformat(str(exp)[:10])
                    except ValueError:
                        pub_day = None
        else:
            exp = item.get("expected_obs") or item.get("have_max")
            if exp:
                try:
                    pub_day = date.fromisoformat(str(exp)[:10])
                except ValueError:
                    pub_day = None
        if pub_day is None:
            continue
        resol = expected_resolution_utc(clock_rule, passes, cals, pub_day, rules, outputs)
        if resol is None:
            continue
        item["expected_resolution_utc"] = resol.isoformat().replace("+00:00", "Z")
        if now >= resol + overdue_after:
            flags = list(item.get("flags") or [])
            if "UNKNOWN_OVERDUE" not in flags:
                flags.append("UNKNOWN_OVERDUE")
            item["flags"] = flags
            why = item.get("reason") or ""
            suffix = "UNKNOWN más de 24 h tras la hora prevista de resolución (%s): cuenta como incidencia." % item["expected_resolution_utc"]
            if suffix not in why:
                item["reason"] = (why + " " + suffix).strip()



CHF_METH_BREAK = "CHF_CURVE_METH_BREAK.json"


def chf_meth_break_item(root):
    """t655u (OWNER 13-dic-2026): CHF_CURVE_METH_BREAK.json son metadatos, no una serie con fecha: fuera de la
    frescura y con control de esquema. Válido = marked es true y last_snb1a_daily_date ≤ última fecha de los
    CHF_SPOT_*Y_DAILY.csv (SNB1A). Si no, es una incidencia (ERROR)."""
    root = Path(root)
    js = read_json(root / "data" / CHF_METH_BREAK)
    last_spot = ""
    for f in sorted((root / "data").glob("CHF_SPOT_*Y_DAILY.csv")):
        try:
            lines = [l for l in f.read_text(encoding="utf-8").splitlines()[1:] if l.strip()]
        except OSError:
            continue
        if lines:
            last_spot = max(last_spot, lines[-1].split(",", 1)[0].strip())
    brk = str(js.get("last_snb1a_daily_date") or "")
    problems = []
    if js.get("marked") is not True:
        problems.append("marked no es true")
    if not brk:
        problems.append("falta last_snb1a_daily_date")
    elif not last_spot:
        problems.append("sin CHF_SPOT_*Y_DAILY.csv legibles")
    elif brk > last_spot:
        problems.append("last_snb1a_daily_date %s > última fecha CHF_SPOT_* %s" % (brk, last_spot))
    ok = not problems
    return {"file": CHF_METH_BREAK, "status": "CURRENT" if ok else "ERROR",
            "state": "METADATA" if ok else "SCHEMA_INVALID", "have_max": brk or None, "expected_obs": last_spot or None,
            "flags": ["METADATA"], "publication_frequency": "excluded", "slow_fallback": False,
            "reason": "Metadatos (fuera de frescura): control de esquema " + ("OK" if ok else "; ".join(problems))}


def build(root, now, report=None, require_vps_status=False):
    root = Path(root)
    src = F.TreeSource(str(root))
    report = report if report is not None else F.build(str(root), now, src)
    cals = SC.load_calendars(str(root))
    with (root / "sources/registry.csv").open() as f:
        registry = list(csv.DictReader(f))
    regs = {}
    for r in registry:
        if r["primary_access"].startswith("data/"):
            regs.setdefault(r["primary_access"][5:], []).append(r)
    with (root / "sources/freshness_rules.csv").open() as f:
        cadence = {name: r['frequency'] for r in csv.DictReader(f) for name in r['files'].split(';') if name}
    policy = E.with_daily_checks(E.read_json(root / "sources/policy_evidence.json").get("policies", {}),
                                 E.read_json(root / "data/_ingest/policy_check.json"))
    items = []
    for row in report["outputs"]:
        item = {k: row.get(k) for k in ("file", "state", "have_max", "expected_obs", "calendar", "basis", "reason", "cause")}
        item["flags"] = row.get("flags", [])
        item["status"] = "LATE" if row["state"] in BAD else "CURRENT" if row["state"] in GOOD else "UNKNOWN"
        if row["state"] in ("DUE", "PENDING_TIME_UNKNOWN"):
            item["status"] = "PENDING"
        if row["state"] == "NOT_MONITORED":
            item["status"] = "EXCLUDED"
        # Acta P-11: one observation behind and no scheduled pass yet since it became due is a wait, not an
        # incident (e.g. NZD only arrives with the Mac's evening pass). Two missing (STALE) or over the registry
        # budget (checked below) is still LATE.
        # B1 (2026-10-16, consenso Claude + Argon): esa espera tiene un límite. Gracia = 1 día hábil del calendario
        # del feed desde que la observación se hizo exigible (overdue_since). Pasado el límite, la falta es LATE →
        # needs_repair → agente de mantenimiento + aviso Telegram. Sin overdue_since conocido se mantiene PENDING.
        if row["state"] == "OVERDUE" and row.get("cause") == "SIN_PASADA_PROGRAMADA":
            deadline = sla_deadline(row.get("overdue_since"), row.get("calendar") or "", cals)
            if deadline is not None:
                item["sla_deadline_utc"] = deadline.strftime("%Y-%m-%dT%H:%M:%SZ")
            if deadline is None or now < deadline:
                item.update(status="PENDING", reason="Publicada; espera la próxima pasada programada (1 observación, dentro de plazo"
                            + (" hasta %s UTC)" % item["sla_deadline_utc"] if deadline is not None else ")"))
            else:
                item.update(status="LATE", reason="SLA superado (B1): la observación %s sigue sin llegar 1 día hábil después de ser exigible (%s UTC)"
                            % (row.get("expected_obs"), row.get("overdue_since")))
        # An HTTP success cannot close an outstanding error without a published
        # output; existing ingest_watch also checks these facts independently.
        if outstanding_fetch_failure(row.get("facts", {}).get("by_source") or {}, row['file']):
            item["flags"] = item["flags"] + ["LAST_FETCH_FAILED"]
        for reg in regs.get(row["file"], []):
            # Monthly/manual budgets stay as registered. The calendar is LOCAL.
            d = row.get("have_max")
            if not d and row["file"].endswith(".json"):
                js = read_json(root / "data" / row["file"])
                d = next((str(js[k])[:10] for k in ("latest_session", "report_date", "as_of") if js.get(k)), None)
                if row["file"] == "MFV_G8_state.json" and js.get("metals"):
                    observations = [FR.obs_dates_from_bytes(src.read("MFV_G8_%s.csv" % metal)) for metal in ("XAU", "XAG")]
                    if all(observations):
                        d = min(max(ds) for ds in observations).isoformat()
            if d:
                parsed = FR._parse_date(d)
                budget = float(reg.get("max_staleness_bd") or 0)
                cal = {"EU": "TARGET"}.get(reg["calendar"], reg["calendar"])
                if parsed:
                    age = business_age(parsed, now.date(), cal, cals)
                    item["have_max"] = parsed.isoformat()
                    item["age_business_days"] = age
                    if parsed > now.date():
                        item.update(status="UNKNOWN", reason="Fecha futura: no es una observación corriente")
                    elif budget and age > budget:
                        item.update(status="LATE", reason="Fuera del presupuesto del registro (%s días hábiles %s)" % (budget, cal))
                    elif item["status"] == "EXCLUDED":
                        item.update(status="UNKNOWN", reason="Dentro del presupuesto; calendario exacto de publicación sin validar")
            elif row["file"] not in ("manual/manual_inputs.json",) and reg.get("manual") != "Y":
                item.update(status="MISSING", reason="Sin observación legible para un feed del registro")
        if "LAST_FETCH_FAILED" in item["flags"]:
            item["status"] = "ERROR"
        item['publication_frequency'] = cadence.get(row['file'], 'unknown')
        item['slow_fallback'] = item['publication_frequency'].startswith(('monthly', 'quarterly'))
        if row['file'] == 'ACM_G8_CHF.csv':
            item['frequency_note'] = 'Salida diaria estimada; curva oficial mensual + nominal 10Y diario (NOWCAST)'
        E.refine(root, now, item, policy)
        items.append(item)
    # A recently generated provisional JSON does not prove that CTF was evaluated.
    # 4h operational deadline allows observed scheduler delays; visible separately
    # from the unchanged detector. Before the deadline, require the prior session.
    target = session_due(now - timedelta(hours=4)).isoformat()
    state = read_json(root / "data/s01b/state.json")
    log = read_json(root / "data/s01b/log" / (target + ".json"))
    ok = state.get("t", "") >= target and log.get("t") == target and log.get("final_run") is True
    items.append({"file": "s01b/state.json", "state": "CURRENT" if ok else "FINAL_MISSING",
                  "status": "CURRENT" if ok else "LATE", "have_max": state.get("t"), "expected_obs": target,
                  "reason": "Última evaluación definitiva; PROVISIONAL no cuenta como cierre", "flags": []})
    for item in items:
        if item['file'] == 'S01B.json':
            snapshot = read_json(root / 'data/S01B.json')
            same_session = snapshot.get('as_of') == state.get('t') and snapshot.get('as_of', '') >= target
            # Acta P-11: the afternoon usd_factor run publishes a PROVISIONAL preview of a session newer than the last
            # final; with that final on time it is waiting for its scheduled close, not late.
            preview = snapshot.get('provisional') is True and snapshot.get('as_of', '') > state.get('t', '')
            if item['status'] != 'ERROR' and ok and preview:
                item.update(status='PENDING', expected_obs=target,
                            reason='Vista PROVISIONAL de la sesión %s; el cierre definitivo llega con su pasada programada. Último cierre %s al día.'
                                   % (snapshot.get('as_of'), state.get('t')))
            elif item['status'] != 'ERROR':
                item.update(status='CURRENT' if ok and same_session else 'LATE', expected_obs=target,
                            reason='Fecha del panel contrastada con estado y log definitivos CTF; no certifica por sí sola todas las entradas macro.')
    # The per-section metadata files are checked for presence without pretending
    # that their write timestamp is the observation timestamp.
    for name, key in (("alerts/brief.json", "generated_utc"), ("BOOK_RISK.json", "as_of")):
        d = read_json(root / "data" / name)
        status = "CURRENT" if d.get(key) else "MISSING"
        if key == "generated_utc" and d.get(key):
            try:
                age = (now - datetime.fromisoformat(d[key].replace("Z", "+00:00"))).total_seconds() / 3600
                if age > (78 if now.weekday() in (5, 6, 0) else 30):
                    status = "LATE"
            except ValueError:
                status = "MISSING"
        if name == "BOOK_RISK.json" and d.get(key) != read_json(root / "data/USD_FACTOR.json").get("as_of"):
            status = "LATE"
        items.append({"file": name, "status": status, "state": status, "have_max": d.get(key), "flags": []})
    # A5 (2026-10-16): el calendario oficial de reuniones (data/manual/cb_meetings.csv) debe tener, para cada uno de
    # los 8 bancos centrales, al menos una decisión futura. Si se agota, es una incidencia (revisión trimestral).
    items.extend(cb_calendar_items(root, now))
    items[:] = [i for i in items if i.get("file") != CHF_METH_BREAK]  # la fila EXCLUDED/NOT_MONITORED se sustituye por el control de esquema
    items.append(chf_meth_break_item(root))
    manual = read_json(root / "data/manual/manual_inputs.json")
    for reg in registry:
        if reg.get("manual") != "Y" or not reg.get("manual_expiry_days"):
            continue
        entry = manual.get(reg["feed_id"], {})
        parsed = FR._parse_date(str(entry.get("date") or ""))
        age = (now.date() - parsed).days if parsed else None
        status = "MISSING" if age is None or entry.get("value") is None else "LATE" if age > float(reg["manual_expiry_days"]) else "UNKNOWN"
        if entry.get("disabled"):
            status = "EXCLUDED"     # acta P-11: switched off by the owner's decision, not a missing input
        items.append({"file": "manual/" + reg["feed_id"], "status": status, "state": "MANUAL",
                      "have_max": entry.get("date"), "expected_obs": None, "flags": ["MANUAL"], "publication_frequency": "excluded" if entry.get("disabled") else reg.get("frequency", "unknown"), "slow_fallback": False,
                      "reason": "NO DISPONIBLE: fuente trimestral excluida; máximo mensual" if entry.get("disabled") else "Constante manual; caducidad %s días; no es una observación diaria" % reg["manual_expiry_days"]})
    prev_health = read_json(root / "data/_ingest/health.json")
    raw_status = load_vps_status(root)
    if isinstance(raw_status, dict) and raw_status.get("_invalid"):
        vps_issues = vps_unit_items("bad", now, prev_health.get("generated_utc"), require=require_vps_status)
    else:
        vps_issues = vps_unit_items(raw_status, now, prev_health.get("generated_utc"), require=require_vps_status)
    items.extend(vps_issues)
    # t352u: incidencias = issues[]; UNKNOWN aparte, salvo resolución+24 h.
    try:
        with (root / "sources/freshness_rules.csv").open(encoding="utf-8") as fh:
            overdue_rules = list(csv.DictReader(fh))
        with (root / "sources/schedules.csv").open(encoding="utf-8") as fh:
            overdue_passes = list(csv.DictReader(fh))
        overdue_cals = SC.load_calendars(str(root))
        overdue_outputs = load_freshness_outputs(root)
        mark_unknown_overdue(items, now, overdue_rules, overdue_passes, overdue_cals, overdue_outputs)
    except (OSError, ValueError, KeyError, TypeError, csv.Error):
        pass
    issues = [x for x in items if is_counted_issue(x)]
    unknown = [x for x in items if x["status"] == "UNKNOWN" and "UNKNOWN_OVERDUE" not in (x.get("flags") or [])]
    return {"schema": "G8_HEALTH/1", "generated_utc": now.isoformat().replace("+00:00", "Z"),
            "status": "DEGRADED" if issues else "UNVERIFIED" if unknown else "CURRENT",
            "slow_fallbacks": [x["file"] for x in items if x.get("slow_fallback")],
            "source_priority": "daily > weekly > monthly as last resort; quarterly and slower prohibited",
            "needs_repair": bool(issues), "issues": issues, "unknown_count": len(unknown),
            "source_gaps": [{k: x.get(k) for k in ("file", "state", "have_max", "gap_since", "evidence_source", "reason")}
                            for x in items if x.get("state") in ("SOURCE_RANGE_GAP", "INPUT_SOURCE_GAP")],
            "feeds": items,
            "note": "Fechas de observación y calendario de cada fuente. UNKNOWN no significa fresco. EST no es dato oficial."}


def alert_texts(issues):
    """Textos de aviso por incidencia → (alerts, no_remind). t676u: el hueco de fuente (SOURCE_GAP) se avisa UNA vez al
    abrirse (NEW) y UNA vez al cerrarse (RESOLVED, cuando la clave desaparece de issues). Su texto solo lleva datos que
    no cambian mientras dure el hueco (último dato y desde cuándo), nunca el «esperado», que avanza cada día y
    reabriría el aviso; y va en no_remind, así que tampoco hay recordatorio diario. Estado «ya avisado»:
    data/_ingest/health_alert_state.json (AlertBook), que publica el vigilante del VPS tras cada pasada."""
    alerts, no_remind = {}, set()
    for x in issues:
        if x.get("status") == "SOURCE_GAP":
            alerts[x["file"]] = "%s: SOURCE_GAP · último dato oficial %s · la fuente no publica el punto desde %s" % (
                x["file"], x.get("have_max"), x.get("gap_since"))
            no_remind.add(x["file"])
        else:
            alerts[x["file"]] = "%s: %s · dato %s · esperado %s" % (x["file"], x["status"], x.get("have_max"), x.get("expected_obs"))
    return alerts, no_remind


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/_ingest/health.json")
    ap.add_argument("--notify", action="store_true")
    ap.add_argument("--require-vps-status", action="store_true",
                    help="t342u: falta o caducidad de vps_units_status.json cuenta como incidencia")
    ap.add_argument("--at")
    args = ap.parse_args(argv)
    now = datetime.fromisoformat(args.at.replace("Z", "+00:00")) if args.at else datetime.now(timezone.utc)
    require = args.require_vps_status or os.environ.get("G8_REQUIRE_VPS_STATUS") == "1"
    report = build(ROOT, now, require_vps_status=require)
    series.write_atomic(str(ROOT / args.out), (json.dumps(report, ensure_ascii=False, indent=1) + "\n").encode())
    if args.notify:
        book = notify.AlertBook(str(ROOT / "data/_ingest/health_alert_state.json"))
        alerts, no_remind = alert_texts(report["issues"])
        plan = book.plan(alerts, now.timestamp(), no_remind=no_remind)
        # Si queda registrada una alerta anterior del control, la espera no es una recuperación.
        if any(x["file"] == CHF_CONTROL and x["status"] == "PENDING" for x in report["feeds"]):
            plan = [entry for entry in plan if entry[1] != CHF_CONTROL]
        sent, pending = set(), []
        # Bounded batches avoid marking truncated, unseen alerts as delivered.
        for i in range(0, len(plan), 8):
            group = plan[i:i+8]
            msg = "<b>G8 · frescura y evaluación</b>\n" + "\n".join(html.escape(kind + ": " + text) for kind, _, text in group)
            delivery = notify.send(msg)
            if delivery == "SENT":
                sent.update(key for _, key, _ in group)
            elif delivery != "DRY":
                pending.append(msg)
        if os.environ.get("G8_NO_SEND") != "1":
            book.commit(alerts, sent, now.timestamp(), pending)
        if pending:
            print("Health alerts not delivered")
            return 1
    print("Health: %s · %d incidencias · %d sin calendario confirmado" % (report["status"], len(report["issues"]), report["unknown_count"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
