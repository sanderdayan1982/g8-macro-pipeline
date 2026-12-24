"""Read-only freshness checks for sparse B2, licensed options and weekly metals."""
import hashlib
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from g8common import schedule as SC
from g8common.freshness import _parse_date, obs_dates_from_bytes
from metals_provenance import Evidence, OUTPUTS


def timestamp(s):
    d=datetime.fromisoformat(s.replace('Z','+00:00'))
    if d.tzinfo is None: raise ValueError('Missing timezone')
    return d


def b2_evidence_path(root):
    """Prefers the VPS publication record; Mac evidence is only a fallback for tests."""
    latest = root/'data/_ingest/latest'
    vps = latest/'vps-prod__nzchf-tona.json'
    if vps.is_file():
        return vps
    return latest/'mac-primary__nzchf-tona.json'


def official_carries(kept_from_previous, official, all_dates):
    """How many conserved dates count as a carry (t352u / 3b).

    Days marked PROXY when the source does not print (e.g. RBNZ cash gaps) are
    not carries. A conserved official value (no PROXY mark) is a carry: it is
    an incidence and must not vote. A documented T+1 lag (e.g. CME OI) is not
    a carry and is not counted here — it is calendar delay, not a conserved row.
    Does not rewrite kept_from_previous; it only interprets the count.
    """
    kept = int(kept_from_previous or 0)
    official = set(official or [])
    all_dates = set(all_dates or [])
    n_proxy = len(all_dates - official)
    return max(0, kept - n_proxy)


def cash(root, now, item, read_json):
    if item['status'] in ('ERROR','LATE'): return
    try:
        report=read_json(b2_evidence_path(root))
        fetch=report['fetch_detail']['nzd']
        publication=report['families']['NZ-B2']
        file=fetch['files']['NZD_CASH_ON.csv']
        accepted=publication['files']['NZD_CASH_ON.csv']
        local=now.astimezone(ZoneInfo('Pacific/Auckland'))
        due=local.replace(hour=15,minute=0,second=0,microsecond=0)
        cals=SC.load_calendars(str(root))
        while due>local or not SC.is_bd(cals,'NZ',due.date()): due-=timedelta(days=1)
        expected_book=due.date()-timedelta(days=1)
        while not SC.is_bd(cals,'NZ',expected_book): expected_book-=timedelta(days=1)
        book_date=_parse_date(fetch['files']['NZD_BOND_10Y.csv']['max_date'])
        finished=timestamp(fetch['finished_utc'])
        raw=(root/'data/NZD_CASH_ON.csv').read_bytes()
        dates=obs_dates_from_bytes(raw)
        official=dates
        try:
            import feed_proxy as FP
            official=FP.official_dates_from_bytes(raw) or dates
            all_dates=FP.all_dates_from_bytes(raw) or dates
        except Exception:
            all_dates=dates
        latest=max(official) if official else None
        carried=official_carries(file.get('kept_from_previous',0), official, all_dates)
        item['verified_download_utc']=fetch['finished_utc']
        # t352u, orden expresa Sander 23-nov: un valor arrastrado SIN marca PROXY
        # cuenta como incidencia y no vota. Los días PROXY en que la fuente no
        # imprime no cuentan como arrastrados. El desfase T+1 documentado no es un arrastre.
        if carried>0:
            item.update(status='LATE',state='CARRIED_OFFICIAL',
                        have_max=((latest or (max(all_dates) if all_dates else None)).isoformat() if (latest or all_dates) else None),
                        reason='Valor arrastrado sin marca PROXY (%d): cuenta como incidencia y no vota. kept_from_previous no se reescribe.' % carried)
            return
        valid=(fetch['rc']==0 and not fetch.get('errors') and file['status']=='WRITTEN'
               and publication['download_kind']=='FRESH'
               and publication['status'] in ('PUBLISH','PUBLISHED','NOOP') and not publication.get('held')
               and accepted['status'] in ('PUBLISH','NOOP') and not accepted.get('held')
               and latest==_parse_date(file['max_date'])==_parse_date(accepted['src_max'])
               and latest<=now.date() and due<=finished<=now
               and book_date is not None and expected_book<=book_date<=now.date())
        if valid:
            has_proxy=bool(all_dates) and max(all_dates)!=latest
            have=max(all_dates) if has_proxy else latest
            if has_proxy:
                item.update(status='CURRENT',state='PROXY',have_max=have.isoformat(),
                            reason='Última observación oficial B2 en %s, contrastada con descarga y publicación. Huecos posteriores cubiertos con PROXY (NZD_OCR); un dato PROXY no vota y no se hace pasar por overnight oficial.' % latest.isoformat())
            else:
                item.update(status='CURRENT',state='VERIFIED_SPARSE',have_max=latest.isoformat(),
                            reason='Última observación disponible en B2 diario, contrastada con descarga y publicación. Los huecos de cash del proveedor se conservan; no se inventan valores diarios.')
        else:
            item.update(status='UNKNOWN',reason='Falta comprobar la última publicación B2 o su recepción íntegra. Una observación cash dispersa no se rellena.')
    except (KeyError,ValueError,TypeError,OSError):
        item.update(status='UNKNOWN',reason='Evidencia de descarga B2 incompleta; no se certifica frescura.')


def weekday(d, step):
    d+=timedelta(days=step)
    while d.weekday()>=5: d+=timedelta(days=step)
    return d


def options(root, now, item, read_json):
    if item['status']=='ERROR': return
    import build_options_summary as B
    doc=read_json(root/'data/OPTIONS_SURFACE.json')
    state=read_json(root/'data/options/state.json')
    try:
        latest=_parse_date(doc['latest_session'])
        if not latest or latest>=now.date(): raise ValueError('Future or unfinished session')
        folder=root/'data/options/canonical'/latest.isoformat()
        expected_files=[folder/(code+'.csv') for pair in B.CCY.values() for code in pair]
        if not all(p.exists() for p in expected_files): raise ValueError('Incomplete canonical session')
        for p in expected_files:
            rows=B.read_rows(p)
            if not rows or any(r.get('session')!=latest.isoformat() for r in rows): raise ValueError('Wrong canonical session')
        if B.session_metrics(folder,latest.isoformat())!=doc.get('latest'):
            raise ValueError('Summary differs from canonical data')
        if state.get('last_success')!=latest.isoformat():
            item.update(status='UNKNOWN',reason='Estado del colector y resumen no coinciden; verificar sesión sin negociación o publicación incompleta.')
            return
        target=weekday(now.date(),-1)
        release=weekday(target,1)
        deadline=datetime.combine(release,datetime.min.time(),timezone.utc)+timedelta(hours=21)
        due=target if now>=deadline else weekday(target,-1)
        item.update(have_max=latest.isoformat(),expected_obs=target.isoformat(),publication_frequency='daily',
                    expected_publication_utc=deadline.isoformat())
        if latest<due:
            item.update(status='LATE',reason='Falta una sesión tras la ventana del colector (último intento 17 UTC + margen operativo 4 h). Revisar disponibilidad del proveedor.')
        elif latest<target:
            item.update(status='PENDING',state='AWAITING_PUBLICATION',reason='Resumen y 12 archivos canónicos coherentes. Próxima sesión pendiente de ventana de publicación: '+deadline.isoformat()+'. El OI del viernes espera al siguiente día laborable; no se compra ni descarga dato adicional.')
        else:
            item.update(status='CURRENT',state='VERIFIED_CANONICAL',reason='Sesión diaria coherente entre estado, 12 archivos canónicos y resumen; calendario operativo del colector, sin certificar calidad de mercado por la sola frescura.')
    except (KeyError,ValueError,TypeError,OSError) as exc:
        item.update(status='ERROR',reason='Inconsistencia en opciones: '+str(exc))


def metals(root, now, item, read_json):
    if item['status']=='ERROR': return
    proof=read_json(root/'data/_ingest/metals_provenance.json')
    ledger=read_json(root/'data/_ingest/latest/actions__job_metals.json')
    try:
        attempted=timestamp(ledger['written_utc'])
        generated=timestamp(proof['generated_utc']) if proof else None
        if (ledger.get('failed') or ledger.get('time_limited') or ledger.get('unrestorable')) and (not generated or attempted>=generated):
            item.update(status='ERROR',reason='Última ejecución de metales falló o agotó el plazo; se conserva la publicación completa anterior.')
            return
    except (KeyError,ValueError,TypeError):
        pass
    if not proof:
        item.update(status='UNKNOWN',reason='Falta manifiesto de entradas originales y huellas de la publicación semanal de metales.')
        return
    try:
        if proof['status']!='VERIFIED': raise ValueError(proof.get('error') or 'Failed publication')
        generated=timestamp(proof['generated_utc'])
        anchor=_parse_date(proof['anchor'])
        # Weekly Saturday job: next Tuesday output due at the end of Saturday UTC.
        sunday=now.date()-timedelta(days=(now.weekday()+1)%7)
        expected=sunday-timedelta(days=5)
        if not anchor or anchor>now.date() or generated>now: raise ValueError('Future evidence')
        if anchor<expected:
            item.update(status='LATE',expected_obs=expected.isoformat(),reason='Falta salida semanal tras terminar la ventana del sábado.')
            return
        evidence=Evidence();evidence.anchor=anchor;evidence.inputs=proof['inputs']
        for metal in ('XAU','XAG'): evidence.validate(metal)
        for name in OUTPUTS:
            if hashlib.sha256((root/'data'/name).read_bytes()).hexdigest()!=proof['outputs'][name]:
                raise ValueError('Output changed without matching evidence: '+name)
        state=read_json(root/'data/MFV_G8_state.json')
        for metal in ('XAU','XAG'):
            dates=obs_dates_from_bytes((root/'data'/('MFV_G8_'+metal+'.csv')).read_bytes())
            if not dates or max(dates)!=anchor or _parse_date(state['metals'][metal]['cot_as_of'])!=anchor:
                raise ValueError('CSV/state weekly anchor mismatch')
        slow=any(v['publication_frequency']=='monthly' for group in proof['inputs'].values() for v in group.values())
        item.update(status='CURRENT',state='VERIFIED_INPUTS',have_max=anchor.isoformat(),expected_obs=expected.isoformat(),
                    publication_frequency='weekly',slow_fallback=slow,input_evidence=proof['inputs'],
                    reason='Salida semanal ligada por huellas a sus entradas originales verificadas; fechas previas al arrastre. Frescura operativa, no validación de señal o rentabilidad.'+(' Driver mensual activo: último recurso.' if slow else ''))
    except (KeyError,ValueError,TypeError,OSError) as exc:
        item.update(status='ERROR',reason='Evidencia de metales inválida: '+str(exc))


# ── t667u · hueco legítimo del punto 0.5Y de la curva nominal de la BoE ─────────────────────────────────────────
BOE_GAP_EVIDENCE = 'data/_ingest/source_gaps/GBP_BILL_6M.json'
BOE_GAP_MAX_AGE = timedelta(days=5)     # la evidencia la renueva cada pasada de fetch_gbp_bills (diaria)


def _boe_gap(root, now, read_json):
    """Evidencia (escrita por fetch_gbp_bills desde la propia hoja de la BoE) de que la BoE publicó la curva SIN el
    punto 0.5Y. Devuelve (last_real, días_hábiles_sin_punto, evidencia) o None si no hay evidencia válida y reciente
    o si la BoE publicó algún día con valor que no tenemos (eso es un fallo de ingesta y sigue siendo LATE)."""
    ev = read_json(root / BOE_GAP_EVIDENCE)
    try:
        if ev.get('schema') != 'G8_SOURCE_GAP/1' or ev.get('file') != 'GBP_BILL_6M.csv':
            return None
        if not str(ev.get('doc_url', '')).startswith('https://'):
            return None
        verified = timestamp(ev['verified_utc'])
        if verified > now or now - verified > BOE_GAP_MAX_AGE:
            return None
        sheet_last = _parse_date(ev['sheet_last_date'])
        blank = {_parse_date(x) for x in ev['blank_dates']}
        dates = obs_dates_from_bytes((root / 'data/GBP_BILL_6M.csv').read_bytes())
        if not sheet_last or None in blank or not dates:
            return None
        last_real = max(dates)
        cals = SC.load_calendars(str(root))
        days, d = [], last_real
        while True:
            d += timedelta(days=1)
            if d > sheet_last:
                break
            if SC.is_bd(cals, 'GB', d):
                days.append(d)
        if not days or any(x not in blank for x in days):
            return None
        return last_real, days, ev
    except (KeyError, ValueError, TypeError, AttributeError, OSError):
        return None


def boe_short_end_gap(root, now, item, read_json):
    """GBP_BILL_6M y su derivada ACM_G8_GBP. La BoE no publica un punto cuando no hay instrumentos fiables en ese
    plazo (FAQ oficial de https://www.bankofengland.co.uk/statistics/yield-curves), y el 0.5Y queda vacío durante
    semanas o meses mientras 1Y…10Y siguen saliendo. Mientras la hoja de la BoE traiga TODAS las fechas exigibles
    con el 0.5Y vacío, no hay observación exigible que falte: el estado deja de ser un atraso y pasa a
    SOURCE_RANGE_GAP, que NO es dato nuevo (el último dato oficial se conserva sin tocar y nunca se imputa).
    t676u (OWNER 13-dic-2026): un dato al que le falta el 0.5Y desde el 04-dic no está al día. El estado es
    SOURCE_GAP (hueco de fuente = incidencia visible, no CURRENT) y cuenta como incidencia en health.json. Vuelve solo a
    CURRENT cuando la BoE publica otra vez el 0.5Y y la ingesta lo recoge: el motor de frescura da CURRENT y esta
    función no interviene (solo actúa sobre LATE).
    Cualquier otro caso (fecha con valor en la hoja que no tenemos, evidencia ausente o vieja) sigue siendo LATE."""
    if item.get('status') != 'LATE':
        return
    gap = _boe_gap(root, now, read_json)
    if gap is None:
        return
    last_real, days, ev = gap
    have = _parse_date(str(item.get('have_max') or ''))
    expected = _parse_date(str(item.get('expected_obs') or ''))
    if have is None or expected is None:
        return
    flags = [f for f in (item.get('flags') or []) if f != 'CAUSA_CONSULTADA_SIN_NOVEDAD']
    since = days[0].isoformat()
    if item['file'] == 'GBP_BILL_6M.csv':
        if have != last_real or expected > days[-1]:
            return
        item.update(status='SOURCE_GAP', state='SOURCE_RANGE_GAP', flags=flags + ['BOE_0_5Y_NOT_PUBLISHED'],
                    reason=('La BoE publica su curva hasta %s sin el punto 0.5Y desde %s (%d días hábiles): no falta ninguna observación '
                            'exigible. NO es dato nuevo: último dato oficial %s, sin imputar. Regla oficial: %s'
                            % (days[-1].isoformat(), since, len(days), last_real.isoformat(), ev['doc_url'])))
    elif item['file'] == 'ACM_G8_GBP.csv':
        if have != last_real or expected != last_real:
            return
        acm = [(l.split(',')[0], l.rstrip().split(',')[-1]) for l in (root / 'data/ACM_G8_GBP.csv').read_text().splitlines()[1:] if l.strip()]
        after = [q for d, q in acm if _parse_date(d) and _parse_date(d) > last_real]
        others = [max(obs_dates_from_bytes((root / ('data/GBP_BILL_%s.csv' % t)).read_bytes()) or {last_real}) for t in ('1Y', '2Y', '5Y', '10Y')]
        acm_max = max(_parse_date(d) for d, _ in acm)
        if not after:
            # acm_g8 ya no arrastra filas: su última fecha es la última con las 5 entradas (24-dic-2026). No le falta nada.
            if acm_max != last_real:
                return
        elif any('FFILL' not in q for q in after) or acm_max < min(others):
            return      # la salida diaria no cubre lo que sus otras entradas permiten, o no está marcada: sigue LATE
        item.update(status='SOURCE_GAP', state='INPUT_SOURCE_GAP', flags=flags + ['BOE_0_5Y_NOT_PUBLISHED'],
                    reason=('Hereda el hueco de GBP_BILL_6M (la BoE no publica el 0.5Y desde %s): última salida con las 5 entradas = %s; '
                            '%s. NO es dato nuevo completo. Regla oficial: %s'
                            % (since, last_real.isoformat(), 'las %d filas posteriores del CSV salen marcadas FFILL' % len(after) if after
                               else 'el modelo no añade filas sin el 0.5Y', ev['doc_url'])))
    else:
        return
    item.update(evidence_source=ev['doc_url'], gap_since=since, last_official_obs=last_real.isoformat(),
                evidence_verified_utc=ev['verified_utc'])

