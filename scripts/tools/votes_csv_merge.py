#!/usr/bin/env python3
"""Append-only merge for data/votes.csv. Orden ORDEN_ENZO_REVISION-TRIPLE-01 bloque 2.

git_push_retry.sh registers this as the merge driver for data/votes.csv so
`-X theirs` does not replace the file. During a rebase, %A is main and %B is
the commit being replayed. Main's bytes stay a prefix unless a placeholder
row on main (MISSING, INGEST_INCOMPLETE, or STALE with empty id_correo and
hora_recepcion_utc) is replaced by a non-placeholder row from %B. Rows in %B
whose key (fecha_cierre, script, ccy) is absent from %A are appended, in that
order. A FRESH row on main is never replaced.
"""
from __future__ import annotations

import csv
import io
import sys


def _rows(raw):
    if not raw:
        return [], []
    text = raw.decode("utf-8")
    reader = csv.DictReader(io.StringIO(text))
    header = list(reader.fieldnames or [])
    rows = []
    for row in reader:
        if not row:
            continue
        key = (
            (row.get("fecha_cierre") or "").strip(),
            (row.get("script") or "").strip(),
            (row.get("ccy") or "").strip(),
        )
        if not all(key):
            continue
        rows.append((key, row))
    return header, rows


def _cell(row, col):
    """report_date is copied only when the other side already has it.

    A weekly module's publication date is never estimated in this merge.
    """
    return row.get(col) or ""


def _is_placeholder(row):
    estado = (row.get("estado") or "").strip()
    if estado in ("MISSING", "INGEST_INCOMPLETE"):
        return True
    if estado != "STALE":
        return False
    return not (row.get("id_correo") or "").strip() and not (row.get("hora_recepcion_utc") or "").strip()


def _replace_placeholders(main_bytes, replacements, header):
    if not replacements:
        return main_bytes
    text = main_bytes.decode("utf-8")
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()
    if not lines:
        return main_bytes
    names = next(csv.reader([lines[0]]))
    index = {name: i for i, name in enumerate(names)}
    out = [lines[0]]
    for line in lines[1:]:
        if not line:
            out.append(line)
            continue
        cells = next(csv.reader([line]))
        key = tuple(
            cells[index[col]] if col in index and index[col] < len(cells) else ""
            for col in ("fecha_cierre", "script", "ccy")
        )
        replacement = replacements.get(key)
        if replacement is None:
            out.append(line)
            continue
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=header, lineterminator="\n", extrasaction="ignore")
        writer.writerow({col: _cell(replacement, col) for col in header})
        out.append(buf.getvalue().rstrip("\n"))
    rebuilt = newline.join(out)
    if text.endswith(("\n", "\r\n")):
        rebuilt += newline
    return rebuilt.encode("utf-8")


def merge_votes_bytes(main_bytes, other_bytes):
    """Return main_bytes plus rows from other_bytes whose key main does not have.

    A placeholder on main may be replaced by a non-placeholder from other.
    Otherwise main_bytes is a prefix of the result whenever it is empty or
    already ends in a newline. A missing trailing newline is the only byte
    inserted into that prefix, matching scripts/votes_ingest.py append_rows.
    """
    header, have_rows = _rows(main_bytes)
    have = {key: row for key, row in have_rows}
    other_header, other_rows = _rows(other_bytes)
    if not header:
        header = other_header
    missing = []
    replacements = {}
    for key, row in other_rows:
        current = have.get(key)
        if current is None:
            have[key] = row
            missing.append(row)
            continue
        if _is_placeholder(current) and not _is_placeholder(row):
            replacements[key] = row
            have[key] = row
    out = _replace_placeholders(main_bytes, replacements, header) if replacements else main_bytes
    if not missing or not header:
        return out
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=header, lineterminator="\n", extrasaction="ignore")
    for row in missing:
        writer.writerow({col: _cell(row, col) for col in header})
    extra = buf.getvalue().encode("utf-8")
    if not extra:
        return out
    if out and not out.endswith(b"\n"):
        out += b"\n"
    return out + extra


def main(argv):
    if len(argv) != 4:
        print("usage: votes_csv_merge.py ancestor current other", file=sys.stderr)
        return 2
    current, other = argv[2], argv[3]
    with open(current, "rb") as fh:
        main_bytes = fh.read()
    with open(other, "rb") as fh:
        other_bytes = fh.read()
    merged = merge_votes_bytes(main_bytes, other_bytes)
    with open(current, "wb") as fh:
        fh.write(merged)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
