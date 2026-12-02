#!/usr/bin/env python3
"""Driver de merge git para data/_ingest/watch_state.json (orden t460u, Sander 2-dic-2026).

Varios jobs (VPS y Actions) refrescan ese fichero, cada uno en su clon, y lo empujan a main con
``rebase -X theirs``. Como el JSON se reescribe entero, en un conflicto ganaba el fichero del último job y
se perdía la actualización del otro. Este driver (``merge.watchStateJson.driver``) fusiona por clave.
Un driver de .gitattributes tiene prioridad sobre ``-X theirs``.

Uso de git: ``watch_state_merge.py %O %A %B`` (ancestro, actual, otro). Durante un rebase %A es main y %B el
commit que se reaplica. El resultado se escribe en %A. Salida 0 = fusión limpia; ≠0 = conflicto real.

Reglas (3 vías: la base solo sirve para saber qué lado borró o cambió una clave):
  · active: clave por clave; si los dos tocan la misma alerta gana la de sent_ts más reciente.
  · notified_day y claves extra: se UNEN; con la misma clave en dos versiones gana la del día (y ts) más reciente.
  · doctor: gana la marca más reciente, por día y ts.
  · pending: unión sin duplicados, tope de 50 (se queda con las últimas, como AlertBook.commit: undelivered[-50:]).
  · un lado que borró una clave que el otro no tocó, la borra (alerta resuelta); si el otro la cambió, se conserva.
  · empate de fecha o dos valores sin fecha: gana el commit que se reaplica (%B, = -X theirs de hoy).
  · si el JSON de base, actual u otro no se puede leer o no tiene la forma esperada, FALLA (rc 1) y %A no se toca:
    el push aborta como hoy, nunca se queda con un solo lado. Una base vacía (alta en los dos lados) vale {}.
Formato de salida igual al de AlertBook.commit: indent=1, sort_keys, ensure_ascii=False, sin salto final.
"""
from __future__ import annotations

import json
import sys

PENDING_CAP = 50
_MISSING = object()
_KNOWN = ("active", "pending", "notified_day")


class WatchStateMergeError(ValueError):
    pass


def _load(raw, label, allow_empty=False):
    if raw is None or (allow_empty and not raw.strip()):
        return {}
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise WatchStateMergeError("%s: JSON ilegible" % label)
    if not isinstance(doc, dict):
        raise WatchStateMergeError("%s: la raíz no es un objeto" % label)
    for key, kind in (("active", dict), ("notified_day", dict), ("pending", list)):
        if key in doc and not isinstance(doc[key], kind):
            raise WatchStateMergeError("%s: «%s» no es %s" % (label, key, kind.__name__))
    return doc


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0


def _stamp_active(v):
    return (_num(v.get("sent_ts")),) if isinstance(v, dict) else None


def _stamp_day_ts(v):
    """(día, ts) de una marca {"day","ts"}; None si el valor no lleva fecha."""
    if isinstance(v, dict) and ("day" in v or "ts" in v or "sent_ts" in v):
        return (str(v.get("day") or ""), _num(v.get("ts", v.get("sent_ts"))))
    return None


def _newer(ours, theirs, stamp):
    """True si gana «ours» (solo si es estrictamente más reciente); el empate y lo sin fecha dan «theirs»."""
    so, st = stamp(ours), stamp(theirs)
    return so is not None and st is not None and so > st


def merge_map(base, ours, theirs, stamp):
    out = {}
    for key in set(base) | set(ours) | set(theirs):
        b, o, t = base.get(key, _MISSING), ours.get(key, _MISSING), theirs.get(key, _MISSING)
        if o == t:
            val = o
        elif t == b:
            val = o                     # solo cambió/borró «ours»
        elif o == b:
            val = t                     # solo cambió/borró «theirs»
        elif o is _MISSING:
            val = t                     # uno borró y el otro cambió: se conserva lo cambiado
        elif t is _MISSING:
            val = o
        else:
            val = o if _newer(o, t, stamp) else t
        if val is not _MISSING:
            out[key] = val
    return out


def merge_pending(base, ours, theirs):
    def key(item):
        return json.dumps(item, sort_keys=True, ensure_ascii=False)
    base_k = {key(i) for i in base}
    ours_k = {key(i) for i in ours}
    theirs_k = {key(i) for i in theirs}
    out, seen = [], set()
    for item in list(ours) + list(theirs):
        k = key(item)
        if k in seen:
            continue
        # entregado/quitado por un lado desde la base, y el otro lado no lo cambió: no resucita
        if k in base_k and (k not in ours_k or k not in theirs_k):
            continue
        seen.add(k)
        out.append(item)
    return out[-PENDING_CAP:]


def merge_docs(base, ours, theirs):
    out = {}
    extra_b = {k: v for k, v in base.items() if k not in _KNOWN}
    extra_o = {k: v for k, v in ours.items() if k not in _KNOWN}
    extra_t = {k: v for k, v in theirs.items() if k not in _KNOWN}
    out.update(merge_map(extra_b, extra_o, extra_t, _stamp_day_ts))      # incluye «doctor»
    out["active"] = merge_map(base.get("active", {}), ours.get("active", {}), theirs.get("active", {}), _stamp_active)
    out["pending"] = merge_pending(base.get("pending", []), ours.get("pending", []), theirs.get("pending", []))
    if any("notified_day" in d for d in (base, ours, theirs)):
        out["notified_day"] = merge_map(base.get("notified_day", {}), ours.get("notified_day", {}),
                                        theirs.get("notified_day", {}), _stamp_day_ts)
    return out


def merge_bytes(base_raw, ours_raw, theirs_raw):
    base = _load(base_raw, "base", allow_empty=True)
    ours = _load(ours_raw, "actual (main)")
    theirs = _load(theirs_raw, "otro (commit que se reaplica)")
    merged = merge_docs(base, ours, theirs)
    return json.dumps(merged, indent=1, ensure_ascii=False, sort_keys=True).encode("utf-8")


def main(argv):
    if len(argv) != 4:
        print("usage: watch_state_merge.py ancestor current other", file=sys.stderr)
        return 2
    paths = argv[1:]
    try:
        raws = []
        for p in paths:
            with open(p, "rb") as fh:
                raws.append(fh.read())
        merged = merge_bytes(*raws)
    except (OSError, WatchStateMergeError) as e:
        print("watch_state_merge: conflicto real, no se fusiona: %s" % (e if isinstance(e, WatchStateMergeError)
                                                                        else type(e).__name__), file=sys.stderr)
        return 1
    with open(paths[1], "wb") as fh:
        fh.write(merged)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
