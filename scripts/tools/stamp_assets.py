#!/usr/bin/env python3
"""Pone en docs/index.html la huella del contenido de cada programa y estilo propio: js/health.js?v=<8 cifras>.

Por qué: el servidor deja que el navegador guarde js/ y css/ (ahorra tráfico). Sin huella, tras publicar, el navegador
usaba hasta 24 h el programa viejo con la página nueva y la misma Salud daba dos lecturas (reauditoría v2.9.5).
Con la huella, un programa que cambia tiene otra dirección y se pide nuevo en la primera carga.

Uso, después de tocar docs/js o docs/css:  python3 scripts/tools/stamp_assets.py
Solo comprobar (rc 1 si falta):            python3 scripts/tools/stamp_assets.py --check
"""
import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LINK = re.compile(r'((?:src|href)=")((?:js|css)/[\w./-]+\.(?:js|css))(?:\?v=[0-9a-f]+)?(")')


def stamp(html, docs):
    def one(m):
        digest = hashlib.sha256((docs / m.group(2)).read_bytes()).hexdigest()[:8]
        return "%s%s?v=%s%s" % (m.group(1), m.group(2), digest, m.group(3))
    return LINK.sub(one, html)


def main(argv):
    page = ROOT / "docs" / "index.html"
    old = page.read_text(encoding="utf-8")
    new = stamp(old, page.parent)
    if new == old:
        print("stamp_assets: al día")
        return 0
    if "--check" in argv:
        print("stamp_assets: la página apunta a una versión anterior de js/ o css/. Ejecuta: python3 scripts/tools/stamp_assets.py")
        return 1
    page.write_text(new, encoding="utf-8")
    print("stamp_assets: huellas actualizadas")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
