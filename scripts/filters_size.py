"""filters_size.csv — tamaños y compuertas de los módulos FILTRO (t656u, OWNER 13-dic-2026).

Desde el 9-dic-2026, XCCY_G8 (FUNDING GATE), POS_G8 y FFVA_G8 (SIZE FILTER) son filtros de tamaño: sus correos traen
ROLE=FILTER y VOTE_DIR=0 y no votan dirección (votes.csv los trata como ALWAYS_NA). Sus tamaños viven aquí, en un
fichero aparte: votes.csv, su COLUMNS, su inputs_hash y su validador no cambian.

Una fila por fecha (sesión), módulo y divisa o par:
  date, module, script_version, ccy_or_pair, size_buy, size_sell, gate_state, blind, mail_received_at

  POS_G8   SIZE_BY_CCY «EUR:L1.0/S0.5;…» → size_buy = L, size_sell = S. PAIR_SIZE_LONG/SHORT → fila «PAIR:<HOST>».
  FFVA_G8  SIZE_BY_CCY «USD:B1.0/S1.0;…» → size_buy = B, size_sell = S. PAIR_SIZE_LONG/SHORT → fila «PAIR:<HOST>».
  XCCY_G8  <CCY>_GATE por divisa y FUNDING_GATE global (fila «ALL») → gate_state OK / REDUCE / CUT.
  blind    true cuando el valor viene como «?», NA o STALE (el filtro está ciego ese día). Nunca se imputa.

Append-only: una (date, module, ccy_or_pair) ya escrita no se reescribe.
"""
import csv
import io
import os
import re

COLUMNS = ["date", "module", "script_version", "ccy_or_pair", "size_buy", "size_sell",
           "gate_state", "blind", "mail_received_at"]
FILTER_MODULES = ("XCCY_G8", "POS_G8", "FFVA_G8")
GATES = ("OK", "REDUCE", "CUT")
BLIND_TOKENS = ("?", "NA", "N/A", "STALE", "")
CCYS = ("USD", "EUR", "GBP", "JPY", "AUD", "NZD", "CAD", "CHF", "XAU", "XAG")
_NUM = re.compile(r"^\d+(\.\d+)?$")


class FiltersSizeError(ValueError):
    pass


def _iso(when):
    if when is None:
        return ""
    if hasattr(when, "strftime"):
        return when.strftime("%Y-%m-%dT%H:%M:%SZ")
    return str(when)


def _size(tok):
    tok = (tok or "").strip()
    if _NUM.match(tok):
        return tok, False
    return "", True


def _parse_size_by_ccy(text, buy_letter):
    """«EUR:L1.0/S0.5;GBP:L1.0/S1.0» → {ccy: (buy, sell, blind)}."""
    out = {}
    for chunk in (text or "").split(";"):
        if ":" not in chunk:
            continue
        ccy, rest = chunk.split(":", 1)
        buy = sell = ""
        for part in rest.split("/"):
            part = part.strip()
            if part[:1] == buy_letter:
                buy = part[1:]
            elif part[:1] == "S":
                sell = part[1:]
        b, bb = _size(buy)
        s, sb = _size(sell)
        out[ccy.strip()] = (b, s, bb or sb)
    return out


def rows_for_module(name, kv, received_at, session):
    ver = kv.get("SCRIPT_VERSION", "")
    host = (kv.get("HOST", "") or "").split(":")[-1]
    when = _iso(received_at)
    rows = []

    def row(key, buy="", sell="", gate="", blind=False):
        rows.append({"date": session, "module": name, "script_version": ver, "ccy_or_pair": key,
                     "size_buy": buy, "size_sell": sell, "gate_state": gate,
                     "blind": "true" if blind else "false", "mail_received_at": when})

    if name in ("POS_G8", "FFVA_G8"):
        letter = "L" if name == "POS_G8" else "B"
        for ccy, (b, s, blind) in _parse_size_by_ccy(kv.get("SIZE_BY_CCY", ""), letter).items():
            row(ccy, b, s, blind=blind)
        if "PAIR_SIZE_LONG" in kv or "PAIR_SIZE_SHORT" in kv:
            b, bb = _size(kv.get("PAIR_SIZE_LONG", ""))
            s, sb = _size(kv.get("PAIR_SIZE_SHORT", ""))
            row("PAIR:%s" % host, b, s, blind=bb or sb)
    elif name == "XCCY_G8":
        if "FUNDING_GATE" in kv:
            g = kv.get("FUNDING_GATE", "").strip().upper()
            row("ALL", gate=g if g in GATES else "", blind=g not in GATES)
        for ccy in CCYS:
            key = "%s_GATE" % ccy
            if key in kv:
                g = kv.get(key, "").strip().upper()
                row(ccy, gate=g if g in GATES else "", blind=g not in GATES)
    return rows


def rows_from_messages(messages, session, parse_payload, parse_when, bar_wat_date):
    """Último correo de cada módulo filtro en la sesión (partes del mismo SNAPSHOT_ID unidas). Solo correos con
    ROLE=FILTER o VOTE_DIR=0: un correo antiguo sin ROLE no entra aquí (sigue en votes.csv como estaba)."""
    session_iso = session.isoformat() if hasattr(session, "isoformat") else str(session)
    snaps = {}
    for mail in messages or []:
        kv = parse_payload(mail.get("body") or "")
        name = (kv or {}).get("MODULE", "")
        if name not in FILTER_MODULES:
            continue
        bar = str(kv.get("BAR_CLOSE_MS", ""))
        if not bar.isdigit() or bar_wat_date(int(bar)).isoformat() != session_iso:
            continue
        key = (name, kv.get("SNAPSHOT_ID") or bar)
        cur = snaps.setdefault(key, {"kv": {}, "sent": 0, "when": None})
        cur["kv"].update(kv)
        sent = int(kv.get("SENT_MS") or 0) if str(kv.get("SENT_MS") or "0").isdigit() else 0
        cur["sent"] = max(cur["sent"], sent)
        when = parse_when(mail.get("date"))
        if when is not None and (cur["when"] is None or when > cur["when"]):
            cur["when"] = when
    # Solo instantáneas de filtro (ROLE=FILTER o VOTE_DIR=0). Si sigue llegando una versión antigua sin ROLE
    # (p. ej. FFVA 1.6.0 junto a 1.6.1 el 11-12), no entra aquí: sigue en votes.csv como estaba.
    latest = {}
    for (name, _), v in snaps.items():
        kv = v["kv"]
        if kv.get("ROLE", "").upper() != "FILTER" and str(kv.get("VOTE_DIR", "")).strip() != "0":
            continue
        if name not in latest or v["sent"] >= latest[name]["sent"]:
            latest[name] = v
    rows = []
    for name in FILTER_MODULES:
        v = latest.get(name)
        if not v:
            continue
        kv = v["kv"]
        rows.extend(rows_for_module(name, kv, v["when"], session_iso))
    return rows


def validate_text(text):
    """→ lista de problemas (vacía = válido)."""
    problems = []
    rdr = csv.reader(io.StringIO(text or ""))
    head = next(rdr, None)
    if head != COLUMNS:
        return ["cabecera %r != %r" % (head, COLUMNS)]
    seen = set()
    for i, r in enumerate(rdr, start=2):
        if not r:
            continue
        if len(r) != len(COLUMNS):
            problems.append("fila %d: %d campos" % (i, len(r)))
            continue
        d = dict(zip(COLUMNS, r))
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", d["date"]):
            problems.append("fila %d: fecha %r" % (i, d["date"]))
        if d["module"] not in FILTER_MODULES:
            problems.append("fila %d: módulo %r" % (i, d["module"]))
        for k in ("size_buy", "size_sell"):
            if d[k] and not _NUM.match(d[k]):
                problems.append("fila %d: %s %r" % (i, k, d[k]))
        if d["gate_state"] and d["gate_state"] not in GATES:
            problems.append("fila %d: gate_state %r" % (i, d["gate_state"]))
        if d["module"] == "XCCY_G8" and (d["size_buy"] or d["size_sell"]):
            problems.append("fila %d: XCCY no lleva tamaños" % i)
        if d["module"] != "XCCY_G8" and d["gate_state"]:
            problems.append("fila %d: %s no lleva gate_state" % (i, d["module"]))
        if d["blind"] not in ("true", "false"):
            problems.append("fila %d: blind %r" % (i, d["blind"]))
        key = (d["date"], d["module"], d["ccy_or_pair"])
        if key in seen:
            problems.append("fila %d: duplicada %s" % (i, "/".join(key)))
        seen.add(key)
    return problems


def append_rows(path, rows):
    """Append-only. → nº de filas nuevas. Valida antes y después; inválido → FiltersSizeError y no escribe."""
    existing = ""
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            existing = fh.read()
        bad = validate_text(existing)
        if bad:
            raise FiltersSizeError("filters_size.csv inválido: %s" % "; ".join(bad[:3]))
    have = set()
    for r in csv.DictReader(io.StringIO(existing)):
        have.add((r["date"], r["module"], r["ccy_or_pair"]))
    new = [r for r in rows if (r["date"], r["module"], r["ccy_or_pair"]) not in have]
    if not new:
        return 0
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator="\n")
    if not existing:
        w.writeheader()
    for r in new:
        w.writerow({k: r.get(k, "") for k in COLUMNS})
    text = existing + buf.getvalue()
    bad = validate_text(text)
    if bad:
        raise FiltersSizeError("filas nuevas inválidas: %s" % "; ".join(bad[:3]))
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)
    return len(new)
