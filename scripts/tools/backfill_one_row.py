#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
backfill_one_row.py  (t485u · orden de Sander 5-dic-2026)
=========================================================
ONE-SHOT: inserta UNA fila que falta en data/RY_G8_EUR.csv o data/RY_G8_JPY.csv. No sustituye a los backfills
históricos (backfill_eur_real.py / backfill_jpy_real.py reescriben de más y no se usan para esto).

QUÉ HACE
--------
1. Si la fecha YA está en el CSV -> NOOP (rc 0, mensaje claro). No descarga nada.
2. Si falta: descarga el dato OFICIAL de ESA fecha con las mismas fuentes y la misma petición que el fetch diario
     EUR: libro mensual vigente del Bundesbank, hoja DD.MM.YYYY de esa fecha (fetch_eur_real.discover_xlsx_url /
          http_bytes / _sheets_by_date / compute_sheet: descubrimiento, descarga, hoja y cálculo del diario)
     JPY: fichero ES{YYMMDD}.csv del JSDA (fetch_jpy_real._fetch_day / parse_csv / compute, el mismo del diario)
3. Calcula la fila con las MISMAS funciones del fetch diario, IMPORTADAS (nada copiado), y la renderiza con el
   MISMO escritor del diario (fetch_eur_real.render_upsert / fetch_jpy_real.render_csv_multi), en memoria.
4. GUARDA: el contenido nuevo frente al actual debe ser exactamente UNA línea «+» y cero «-» (y la línea nueva
   es la de esa fecha, entre sus vecinas por orden de fecha, con el resto del fichero byte a byte igual). Si no,
   ABORTA (rc 3) sin escribir: no cambia ninguna otra fila, ni formato, ni fin de línea, ni orden.
5. Escribe de forma atómica (temporal + os.replace) solo si no hay --dry-run.

USO
---
  python scripts/tools/backfill_one_row.py --feed EUR --date 20261201 --dry-run
  python scripts/tools/backfill_one_row.py --feed JPY --date 20260928

RC: 0 OK o NOOP · 1 fuente/cálculo (nada escrito) · 2 uso · 3 guarda del diff (nada escrito).
El informe no imprime cifras del dato: solo fecha, «fila encontrada sí/no» y el recuento del diff.
"""
import argparse
import datetime as dt
import difflib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
ROOT = os.path.dirname(SCRIPTS)
sys.path.insert(0, SCRIPTS)

FEEDS = ("EUR", "JPY")


class SourceError(Exception):
    """La fuente oficial no da la fecha pedida o no se pudo calcular: rc 1, nada escrito."""


class GuardError(Exception):
    """El cambio no es exactamente una línea «+» y cero «-»: rc 3, nada escrito."""


# --------------------------------------------------------------------------- #
# utilidades
# --------------------------------------------------------------------------- #
def parse_date(s):
    s = str(s)
    if len(s) != 8 or not s.isdigit():
        raise ValueError("fecha %r: se espera YYYYMMDD" % s)
    return dt.date(int(s[:4]), int(s[4:6]), int(s[6:8]))     # ValueError si no es una fecha real


def csv_path(feed, root=ROOT):
    return os.path.join(root, "data", "RY_G8_%s.csv" % feed)


def has_row(data, datestr):
    """True si alguna línea de datos del CSV (bytes) empieza por «YYYYMMDD,»."""
    key = (datestr + ",").encode()
    return any(line.startswith(key) for line in data.splitlines())


def diff_counts(old, new):
    """(añadidas, quitadas) por líneas, conservando el fin de línea de cada una."""
    a = old.decode("utf-8").splitlines(keepends=True)
    b = new.decode("utf-8").splitlines(keepends=True)
    add = rem = 0
    for line in difflib.unified_diff(a, b, n=0, lineterm=""):
        if line.startswith("+++") or line.startswith("---") or line.startswith("@@"):
            continue
        if line.startswith("+"):
            add += 1
        elif line.startswith("-"):
            rem += 1
    return add, rem


def check_one_line_insert(old, new, datestr):
    """Guarda: exactamente 1 «+» y 0 «-»; la línea nueva es la de `datestr`, termina en «\\n», cae entre sus
    vecinas por fecha y quitarla devuelve el fichero actual byte a byte. Devuelve (1, 0) o lanza GuardError."""
    add, rem = diff_counts(old, new)
    if (add, rem) != (1, 0):
        raise GuardError("el cambio sería +%d/-%d líneas (se exige +1/-0)" % (add, rem))
    a = old.decode("utf-8").splitlines(keepends=True)
    b = new.decode("utf-8").splitlines(keepends=True)
    idx = [i for i, ln in enumerate(b) if ln.startswith(datestr + ",")]
    if len(idx) != 1:
        raise GuardError("la línea nueva de %s no está exactamente una vez" % datestr)
    k = idx[0]
    if not b[k].endswith("\n") or "\r" in b[k]:
        raise GuardError("la línea nueva no termina en LF")
    if b[:k] + b[k + 1:] != a:
        raise GuardError("el resto del fichero no queda byte a byte igual")

    def key(line):
        head = line.split(",", 1)[0]
        return head if (len(head) == 8 and head.isdigit()) else None
    prev = next((key(x) for x in reversed(b[:k]) if key(x)), None)
    nxt = next((key(x) for x in b[k + 1:] if key(x)), None)
    if (prev is not None and not prev < datestr) or (nxt is not None and not datestr < nxt):
        raise GuardError("la línea nueva no queda en su sitio por fecha")
    return add, rem


# --------------------------------------------------------------------------- #
# fuentes oficiales + cálculo (funciones del diario, importadas)
# --------------------------------------------------------------------------- #
def fetch_eur_book(d):
    """Libro XLSX del Bundesbank del mes de `d` (mismo descubrimiento y descarga que el diario)."""
    import fetch_eur_real as fe
    url, ym = fe.discover_xlsx_url()
    if ym != (d.year, d.month):
        raise SourceError("el libro vigente del Bundesbank es %04d-%02d, no el de %s: este script solo cubre el "
                          "libro vigente" % (ym[0], ym[1], d.strftime("%Y%m%d")))
    return fe.http_bytes(url)


def fetch_jpy_text(d):
    """ES*.csv del JSDA de `d` (misma petición que el diario). None si ese día no hay fichero."""
    import fetch_jpy_real as fj
    return fj._fetch_day(d)


def render_eur(d, path):
    import io
    import fetch_eur_real as fe
    book = fetch_eur_book(d)
    wb, dated = fe._sheets_by_date(io.BytesIO(book))
    names = [s for (sd, s) in dated if sd == d]
    if not names:
        raise SourceError("el libro del Bundesbank no tiene hoja de %s" % d.strftime("%Y%m%d"))
    result = fe.compute_sheet(wb[names[0]], d, strict=False)
    if result is None:
        raise SourceError("la hoja de %s no tiene datos suficientes (>=2 linkers y >=2 nominales)"
                          % d.strftime("%Y%m%d"))
    datestr, row = fe._result_row(result)
    return fe.render_upsert({datestr: row}, path)


def render_jpy(d, path):
    import fetch_jpy_real as fj
    text = fetch_jpy_text(d)
    if text is None:
        raise SourceError("el JSDA no tiene fichero utilizable de %s" % d.strftime("%Y%m%d"))
    try:
        fd, jgbi, noms = fj.parse_csv(text)
        if fd != d:
            raise SourceError("el fichero del JSDA es de otra fecha (%s)" % fd.strftime("%Y%m%d"))
        result = fj.compute(fd, jgbi, noms)
    except SourceError:
        raise
    except Exception as e:                                  # noqa: BLE001
        raise SourceError("%s no calculable (%s)" % (d.strftime("%Y%m%d"), e))
    return fj.render_csv_multi([result], path)[1]


RENDER = {"EUR": render_eur, "JPY": render_jpy}


# --------------------------------------------------------------------------- #
# escritura atómica
# --------------------------------------------------------------------------- #
def write_atomic(path, data):
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def run(feed, datestr, dry_run=False, root=ROOT, out=sys.stdout):
    """Devuelve el rc. Nunca imprime cifras del dato."""
    d = parse_date(datestr)
    path = csv_path(feed, root)
    with open(path, "rb") as f:
        old = f.read()
    label = "RY_G8_%s %s" % (feed, datestr)
    if has_row(old, datestr):
        print("NOOP: %s ya existe en el CSV; no se descarga ni se escribe nada. Fila encontrada: sí." % label,
              file=out)
        return 0
    print("%s: la fila falta; se busca el dato oficial de esa fecha." % label, file=out)
    try:
        new = RENDER[feed](d, path)
    except SourceError as e:
        print("ERROR de fuente: %s. No se escribe nada." % e, file=out)
        return 1
    try:
        add, rem = check_one_line_insert(old, new, datestr)
    except GuardError as e:
        print("ABORTA (guarda del diff): %s. No se escribe nada." % e, file=out)
        return 3
    print("Fila oficial encontrada: sí. Diff: +%d/-%d línea(s)." % (add, rem), file=out)
    if dry_run:
        print("[--dry-run] no se escribe nada.", file=out)
        return 0
    write_atomic(path, new)
    with open(path, "rb") as f:
        if f.read() != new:
            print("ERROR: lo escrito no coincide con lo calculado.", file=out)
            return 3
    print("Escrito %s: +1/-0." % label, file=out)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Inserta UNA fila que falta en RY_G8_EUR.csv / RY_G8_JPY.csv")
    ap.add_argument("--feed", required=True, choices=FEEDS)
    ap.add_argument("--date", required=True, metavar="YYYYMMDD")
    ap.add_argument("--dry-run", action="store_true", help="descarga y comprueba el diff; NO escribe")
    ap.add_argument("--root", default=ROOT, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    try:
        parse_date(args.date)
    except ValueError as e:
        ap.error(str(e))
    return run(args.feed, args.date, dry_run=args.dry_run, root=args.root)


if __name__ == "__main__":
    sys.exit(main())
