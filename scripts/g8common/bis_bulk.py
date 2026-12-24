"""Official BIS WS_CBPOL flat bulk export: same daily series, independent delivery channel."""
import csv
import io
import math
import zipfile

URL = 'https://data.bis.org/static/bulk/WS_CBPOL_csv_flat.zip'


def parse(body, country, start, end):
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        names = [n for n in z.namelist() if n.rsplit('/',1)[-1] == 'WS_CBPOL_csv_flat.csv']
        if len(names) != 1 or z.getinfo(names[0]).file_size > 600_000_000:
            raise ValueError('BIS bulk: unexpected archive member or size')
        with z.open(names[0]) as f:
            return parse_csv(io.TextIOWrapper(f, encoding='utf-8-sig'), country, start, end)


def parse_csv(stream, country, start, end):
    reader = csv.DictReader(stream)
    columns = {k.split(':',1)[0]: k for k in reader.fieldnames or []}
    required = {'FREQ','REF_AREA','TIME_PERIOD','OBS_VALUE','UNIT_MEASURE','UNIT_MULT'}
    if not required <= columns.keys():
        raise ValueError('BIS bulk: required dimensions absent')
    out = {}
    for row in reader:
        def val(k): return (row.get(columns.get(k,'')) or '').split(':',1)[0].strip()
        if val('FREQ') != 'D' or val('REF_AREA') != country:
            continue
        d = val('TIME_PERIOD')
        if not start <= d <= end or val('OBS_STATUS') == 'M' or not val('OBS_VALUE'):
            continue
        if val('UNIT_MEASURE') != '368' or val('UNIT_MULT') != '0':
            raise ValueError('BIS bulk: units changed')
        v = float(val('OBS_VALUE'))
        if not math.isfinite(v):
            raise ValueError('BIS bulk: non-finite rate')
        key = d.replace('-', '')
        if key in out and out[key] != v:
            raise ValueError('BIS bulk: conflicting daily observation')
        out[key] = v
    if not out:
        raise ValueError('BIS bulk: daily country series missing')
    return sorted(out.items())


def verify_overlap(rows, published):
    candidate, old = dict(rows), dict(published)
    common = sorted(candidate.keys() & old.keys())[-20:]
    if len(common) < 20 or any(abs(candidate[d]-old[d]) > 0.00005 for d in common):
        raise ValueError('BIS bulk: 20 matching observations required before fallback publication')
    return len(common)


# ── Cortacircuitos del BIS entre pasos del mismo job (lote 1, 24-dic-2026) ─────────────────────────────────────
# Cinco pasos piden la misma API. Si el primero agota sus reintentos, los demás no repiten la espera completa:
# hacen UN intento y siguen con bulk / banco central directo / decisiones, igual que antes. Solo actúa donde el
# workflow lo pide (G8_BIS_BREAKER=1 en daily_update.yml). Sin esa variable (ejecución manual, tests) o sin fichero
# de marca (primer paso) el comportamiento es el de siempre.
DOWN_FLAG = 'g8_bis_api_down'


def _flag_path():
    import os
    base = os.environ.get('RUNNER_TEMP')
    return os.path.join(base, DOWN_FLAG) if base and os.environ.get('G8_BIS_BREAKER') == '1' else None


def api_is_down():
    import os
    p = _flag_path()
    return bool(p) and os.path.exists(p)


def mark_api_down():
    p = _flag_path()
    if p:
        with open(p, 'w', encoding='utf-8') as fh:
            fh.write('down\n')


def api_requests(ctx):
    if api_is_down():
        print('BIS API marcada caída por un paso anterior del job: un solo intento')
        return ctx.requests(provider='bis', max_attempts=1)
    return ctx.requests(provider='bis')
