"""Read-only evidence for operational health; never changes source/model data."""
import csv
import json
import math
from datetime import datetime, timedelta, timezone
from g8common.freshness import _parse_date
import health_derivatives as HD


def read_json(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def rate_rows(path, today):
    try:
        with path.open() as f:
            rows = csv.DictReader(line for line in f if line.strip() and not line.startswith('#'))
            out = []
            for row in rows:
                d = _parse_date(str(row.get('DATE') or row.get('Date') or ''))
                value = row.get('CLOSE', row.get('Value'))
                try:
                    v = float(value)
                except (TypeError, ValueError):
                    continue
                if d and math.isfinite(v) and d <= today:
                    out.append((d, v))
            return sorted(out)
    except OSError:
        return []


def with_daily_checks(policy, state):
    """Orden de Sander (25-dic-2026): la comprobación diaria contra la web oficial renueva la VIGENCIA de la nota.

    Nunca cambia el tipo ni la fecha efectiva: si la nota del dueño ya no es la que se comprobó, la renovación
    automática no cuenta. Un desacuerdo con la web oficial se marca y anula cualquier vigencia."""
    out = dict(policy)
    for name, chk in ((state or {}).get('checks') or {}).items():
        ev = policy.get(name)
        if not isinstance(ev, dict) or not isinstance(chk, dict):
            continue
        try:
            same = (math.isclose(float(chk['rate']), float(ev['rate']), abs_tol=1e-8, rel_tol=0)
                    and chk['effective_on_or_before'] == ev['effective_on_or_before'])
            if not same:
                continue
            if chk.get('result') == 'MISMATCH':
                if chk['checked_at'] > ev['verified_at']:
                    out[name] = dict(ev, official_mismatch=str(chk.get('detail') or 'desacuerdo con la web oficial'))
            elif chk.get('verified_at') and chk['verified_at'] > ev['verified_at']:
                out[name] = dict(ev, verified_at=chk['verified_at'], expires_at=chk['expires_at'], source=chk['source'])
        except (KeyError, TypeError, ValueError):
            continue
    return out


# El calendario oficial es el dueño de la fecha de reunión. next_review_at solo se usa si el archivo no está.
POLICY_CB = {
    "GB_POLICY.csv": "GB",
    "JP_POLICY.csv": "JP",
    "CH_POLICY.csv": "CH",
    "AU_POLICY.csv": "AU",
    "NZD_OCR.csv": "NZ",
}


def _calendar_dates(root, country):
    """Fechas de decisión del país, o None si el calendario no está (se conserva next_review_at)."""
    path = root / "data" / "manual" / "cb_meetings.csv"
    if not path.exists():
        return None
    try:
        with path.open(encoding="utf-8") as fh:
            rows = csv.DictReader(l for l in fh if l.strip() and not l.lstrip().startswith("#"))
            out = []
            for row in rows:
                if (row.get("country") or "").strip() != country:
                    continue
                d = _parse_date(str(row.get("decision_date") or ""))
                if d:
                    out.append(d)
        return sorted(set(out))
    except OSError:
        return None


def _was_monitoring_exclusion(item):
    """Feed already parked as excluded from freshness surveillance."""
    return item.get('status') == 'EXCLUDED' or (
        item.get('publication_frequency') == 'excluded' and item.get('state') == 'NOT_MONITORED'
    )


def _restore_exclusion(item, prior):
    """Keep a diagnostic note and do not let a later check flip EXCLUDED to an issue."""
    # UNKNOWN is included: a later consistency check (e.g. collector state vs
    # summary) must not leave an already-excluded feed as "sin verificar".
    if item.get('status') not in ('ERROR', 'LATE', 'MISSING', 'UNKNOWN'):
        return
    item['note'] = item.get('reason')
    item['status'] = 'EXCLUDED'
    if prior.get('state') is not None:
        item['state'] = prior['state']
    if prior.get('publication_frequency'):
        item['publication_frequency'] = prior['publication_frequency']
    if prior.get('reason') is not None:
        item['reason'] = prior['reason']


def refine(root, now, item, policy):
    name = item['file']
    keep_excluded = _was_monitoring_exclusion(item)
    prior = {k: item.get(k) for k in ('status', 'state', 'reason', 'publication_frequency')}
    # Absence is intentional but remains visible. Never relabel annual estimates monthly.
    if name == 'OFFICIAL_GOLD_DEMAND.csv':
        exists = (root / 'data' / name).exists()
        item.update(status='ERROR' if exists else 'EXCLUDED', state='PROHIBITED' if exists else 'RETIRED',
                    publication_frequency='excluded', slow_fallback=False,
                    reason='RETIRADO: archivo anual y estimado, no mensual. Sin sustituto mensual validado; oro usa su especificación baseline existente.')
        return
    if name.startswith('MFV_G8_walkforward_'):
        item.update(status='EXCLUDED', state='DIAGNOSTIC', publication_frequency='diagnostic',
                    reason='Diagnóstico de calibración; no es una serie de mercado ni prueba de frescura. No se le atribuye una fecha de observación.')
        return
    if name in ('GBP_BILL_6M.csv', 'ACM_G8_GBP.csv'):
        HD.boe_short_end_gap(root, now, item, read_json)
    if name == 'NZD_CASH_ON.csv':
        HD.cash(root, now, item, read_json)
        return
    if name == 'OPTIONS_SURFACE.json':
        HD.options(root, now, item, read_json)
        if keep_excluded:
            _restore_exclusion(item, prior)
        return
    if name.startswith('MFV_G8_'):
        HD.metals(root, now, item, read_json)
        return
    if name == 'FLOOR_USD.csv':
        observations = rate_rows(root / 'data' / name, now.date())
        if observations:
            effective = observations[-1][0]
            announced = item.get('have_max')
            item['have_max'] = effective.isoformat()
            item['announced_max'] = announced
            expected = _parse_date(str(item.get('expected_obs') or ''))
            if expected and effective >= expected and item['status'] != 'ERROR':
                item.update(status='CURRENT', state='CURRENT',
                            reason='Última fecha efectiva vigente. Las fechas futuras publicadas por FRED se conservan como anuncios y no cuentan como observaciones actuales.')
            elif expected and effective < expected:
                item.update(status='LATE', reason='Última fecha efectiva anterior a la esperada; los anuncios futuros no cierran el retraso.')
        else:
            item.update(status='MISSING', reason='No hay una observación efectiva vigente; los anuncios futuros no cuentan.')
    evidence = policy.get(name)
    if not evidence or item['status'] == 'ERROR':
        return
    observations = rate_rows(root / 'data' / name, now.date())
    try:
        verified = datetime.fromisoformat(evidence['verified_at'].replace('Z', '+00:00'))
        caps = [datetime.fromisoformat(evidence['expires_at'].replace('Z', '+00:00')),
                verified + timedelta(days=7)]
        meetings = _calendar_dates(root, POLICY_CB[name]) if name in POLICY_CB else None
        if meetings is None:
            next_decision = evidence['next_review_at']
            caps.append(datetime.fromisoformat(next_decision.replace('Z', '+00:00')))
        else:
            # Reunión ya celebrada: verified.date() < decisión <= hoy. Caduca a las 00:00 UTC de ese día.
            held = [d for d in meetings if verified.date() < d <= now.date()]
            if held:
                d0 = min(held)
                caps.append(datetime(d0.year, d0.month, d0.day, tzinfo=timezone.utc))
            upcoming = [d for d in meetings if d > now.date()]
            next_decision = min(upcoming).isoformat() if upcoming else evidence.get('next_review_at')
        expires = min(caps)
        rate = float(evidence['rate'])
        effective = _parse_date(evidence['effective_on_or_before'])
        if not effective or not math.isfinite(rate) or not evidence['source'].startswith('https://'):
            raise ValueError('invalid evidence')
        item.update(evidence_source=evidence['source'], evidence_expires_utc=expires.isoformat(),
                    next_decision=next_decision)
        if evidence.get('official_mismatch'):
            item.update(status='ERROR', state='POLICY_MISMATCH',
                        reason='Desacuerdo con la web oficial: %s. Revisar la última decisión.' % evidence['official_mismatch'])
        elif now < verified:
            item.update(status='UNKNOWN', reason='Verificación oficial con fecha futura: no se puede certificar.')
        elif now >= expires:
            # B1 (2026-10-16): una verificación caducada (7 días o reunión ya celebrada) es una incidencia, no un
            # «sin confirmar»: entra en issues → needs_repair → el agente debe reverificar (mantenimiento.md §3).
            item.update(status='LATE', state='EVIDENCE_EXPIRED',
                        reason='Verificación oficial caducada (%s): requiere nueva consulta de decisión y calendario. No basta repetir el último tipo.' % expires.isoformat())
        elif not observations or observations[-1][0] < effective:
            item.update(status='LATE', reason='Serie anterior a la decisión oficial verificada o sin observación vigente.')
        elif not math.isclose(observations[-1][1], rate, abs_tol=1e-8, rel_tol=0):
            item.update(status='ERROR', reason='Tipo publicado distinto de la decisión oficial verificada; revisar fuente antes de certificar.')
        elif item['status'] != 'LATE':
            item.update(status='CURRENT', state='VERIFIED_POLICY', have_max=observations[-1][0].isoformat(),
                        reason='Tipo vigente contrastado con decisión oficial; verificación limitada a siete días y a la próxima reunión. No es una nueva observación diaria.')
    except (KeyError, ValueError, TypeError):
        item.update(status='UNKNOWN', reason='Evidencia de política incompleta o inválida; no se certifica vigencia.')
