#!/usr/bin/env python3
"""Keep brief.as_of.options when OPTIONS_SURFACE.json is absent.

dashboard_alerts.py sets as_of.options from OPTIONS_SURFACE.json latest_session.
That file lives in the private CME repo and is gitignored here. Workflows that
rebuild the brief without pulling it (intraday_fetch) wrote null and published
that brief. This helper restores a real session date already on disk; it never
invents one.

Order: keep a current date; else OPTIONS_SURFACE.latest_session; else
data/public/CME_OPTIONS_SURFACE_public.json as_of; else the previous brief
from git HEAD. Exit 0 even when nothing can be restored (fail loud in stdout).
"""
import json
import os
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
BRIEF = os.path.join(ROOT, "data", "alerts", "brief.json")
SURFACE = os.path.join(ROOT, "data", "OPTIONS_SURFACE.json")
PUBLIC_SURFACE = os.path.join(ROOT, "data", "public", "CME_OPTIONS_SURFACE_public.json")


def _date(value):
    if isinstance(value, str) and len(value) >= 10 and value[4:5] == "-" and value[7:8] == "-":
        day = value[:10]
        if day[0:4].isdigit() and day[5:7].isdigit() and day[8:10].isdigit():
            return day
    return None


def _load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def _from_surface():
    doc = _load(SURFACE)
    if not doc:
        return None
    return _date(doc.get("latest_session")) or _date(doc.get("as_of"))


def _from_public():
    doc = _load(PUBLIC_SURFACE)
    if not doc:
        return None
    return _date(doc.get("as_of")) or _date(doc.get("latest_session"))


def _from_git_head():
    try:
        raw = subprocess.check_output(
            ["git", "show", "HEAD:data/alerts/brief.json"],
            cwd=ROOT,
            stderr=subprocess.DEVNULL,
        )
        doc = json.loads(raw.decode("utf-8"))
    except (subprocess.CalledProcessError, ValueError, OSError):
        return None
    if not isinstance(doc, dict):
        return None
    as_of = doc.get("as_of") if isinstance(doc.get("as_of"), dict) else {}
    return _date(as_of.get("options"))


def restore(brief):
    as_of = brief.get("as_of") if isinstance(brief.get("as_of"), dict) else None
    if as_of is None:
        brief["as_of"] = {}
        as_of = brief["as_of"]
    current = _date(as_of.get("options"))
    if current:
        return current, "kept"
    for source, reader in (
        ("OPTIONS_SURFACE", _from_surface),
        ("CME_OPTIONS_SURFACE_public", _from_public),
        ("git_HEAD_brief", _from_git_head),
    ):
        day = reader()
        if day:
            as_of["options"] = day
            return day, source
    return None, "missing"


def main():
    brief = _load(BRIEF)
    if brief is None:
        sys.stderr.write("preserve_brief_options_asof: brief.json ausente o ilegible\n")
        return 1
    day, source = restore(brief)
    tmp = BRIEF + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(brief, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, BRIEF)
    print("preserve_brief_options_asof options=%s source=%s" % (day, source))
    return 0


if __name__ == "__main__":
    sys.exit(main())
