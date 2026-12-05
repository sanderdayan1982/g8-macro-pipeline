#!/usr/bin/env python3
"""t491u: status publico de las sesiones cme_options marcadas incompletas.

Lee sources/cme_options_session_exceptions.json y escribe data/public/options_incomplete_sessions.json
(el panel docs/index.html lo lee para el aviso). Sin cifras CME, sin secretos, sin IP.
Determinista: sin fecha de generacion, para que un test compruebe que el fichero versionado
coincide con el de excepciones.

Uso:  python3 scripts/tools/cme_session_exceptions_status.py          # reescribe el status
      python3 scripts/tools/cme_session_exceptions_status.py --check  # rc 1 si esta desfasado
No toca el colector, cme_run_status.py ni ningun fichero congelado.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXCEPTIONS = ROOT / "sources" / "cme_options_session_exceptions.json"
STATUS = ROOT / "data" / "public" / "options_incomplete_sessions.json"
SCHEMA = "G8_CME_OPTIONS_INCOMPLETE_STATUS/1"
LABEL = "incompleta ({})"


def build(exceptions_path=None):
    doc = json.loads(Path(exceptions_path or EXCEPTIONS).read_text(encoding="utf-8"))
    sessions = []
    for item in doc.get("sessions", []):
        reason = str(item.get("reason") or "excepción registrada")
        sessions.append({
            "session": str(item["session"]),
            "status": "incompleta",
            "label": LABEL.format(reason),
            "reason": reason,
            "products": list(item.get("products") or []),
            "evidence": str(item.get("evidence") or ""),
            "order": str(item.get("order") or ""),
        })
    return {
        "schema": SCHEMA,
        "source": "sources/cme_options_session_exceptions.json",
        "note": "Sesiones sin OI publicado por la fuente: vacias, sin ceros ni copias; ningun calculo con OI las usa.",
        "incomplete_sessions": len(sessions),
        "sessions": sessions,
    }


def render(doc):
    return json.dumps(doc, ensure_ascii=False, indent=2) + "\n"


def main(argv):
    text = render(build())
    if "--check" in argv:
        current = STATUS.read_text(encoding="utf-8") if STATUS.exists() else ""
        if current != text:
            print("options_incomplete_sessions.json desfasado")
            return 1
        print("options_incomplete_sessions.json al dia")
        return 0
    STATUS.write_text(text, encoding="utf-8")
    print("escrito", STATUS.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
