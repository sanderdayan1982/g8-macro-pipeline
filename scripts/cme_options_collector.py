#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cme_options_collector.py — v1.1.1 (Gate 1 CLOSED 2026-07-03)
==============================================================
Daily T+1 collector of CME FX options settlements + open interest per strike,
via Databento GLBX.MDP3 (licensed CME distributor). Pure `requests` + stdlib.

v1.1.2 (orden Sander 19-nov, t269u): pending sessions are computed from the
complete sessions already in OUT_DIR (the private canonical/ pulled by the
workflow), not from state.json, so a second run on the same day pays nothing.
state.json is still written (health_derivatives reads it) but never read here.
v1.1.1: cost-guard and pull windows are CAPPED at the dataset's live
available_end (Databento returns HTTP 422 for any query end beyond it —
bites whenever the target session is yesterday). Found in first Actions run.
v1.1.0: env-parameterized paths (G8_OPT_OUT_DIR / G8_OPT_STATE_FILE) so the
same file runs on macOS (launchd, local redundancy) and GitHub Actions
(primary, repo canonical). osascript notify degrades silently off-macOS.
v1.0.2 fixes (found in June backfill):
  - FRIDAY sessions: OI publishes at next Globex open (Sun night/Mon early),
    not Saturday. Pull window and availability guard now extend to the NEXT
    WEEKDAY (+06:00 / +03:30 UTC). Identical behavior Mon-Thu.
  - CME HOLIDAYS (e.g. Juneteenth): zero settles across all 12 products is
    now recognized as "no session" -> clean skip, not noisy failure.
v1.0.1: HTTP 206 accepted; per-product pulls (504 fix); 5xx retries.

Products (frozen scope, NZD excluded per Gate 0):
  Options : EUU, JPU, GBU, ADU, CAU, CHU   (parent symbology X.OPT)
  Futures : 6E, 6J, 6B, 6A, 6C, 6S         (parent symbology X.FUT)

Data model (verified empirically 2026-07-03):
  - schema `statistics`: stat_type 3 = official settlement (price col),
    stat_type 9 = open interest (quantity col).
  - stat_type 6 = cleared volume (quantity col): contracts cleared for the
    instrument on the previous trading date. t186u (Sander, 15-nov-2026):
    stored per contract in a shadow sibling, never in the canonical CSV.
    A missing stat_type 6 is empty (UNAVAILABLE), never 0, never carried
    forward from another session.
  - Settlement of session T publishes ~19:13 UTC of T (stat_flags=2 final).
  - OI of session T publishes ~01:44 UTC of T+1.
  - Grouping key is ts_ref. Pull window: [T 00:00 UTC, T+1 06:00 UTC].
  - schema `definition`: instrument_id -> strike_price, expiration,
    instrument_class (C/P/F).

t186u: every timeseries.get_range body is gzipped under G8_OPT_RAW_DIR
(default ~/Documents/G8_options_pipeline/raw, outside this repo). The
workflow uploads that directory as an Actions artifact. It is never
committed. The shadow volume CSV is derived data, not the raw download.

Guards (noisy failure doctrine):
  availability / cost / schema fingerprint / sanity floors.
  On failure: macOS notification + nonzero exit + no partial files.

Output: OUT_DIR/YYYY-MM-DD/{ROOT}.csv
  session,root,type,symbol,expiry,right,strike,settle,settle_flag,oi
Shadow (not read by the summary, the dashboard, or FXVOL):
  VOLUME_DIR/YYYY-MM-DD/{ROOT}.csv
  session,root,type,symbol,expiry,right,strike,volume

Usage:
  /usr/bin/python3 cme_options_collector.py                     # daily run
  /usr/bin/python3 cme_options_collector.py --session 2026-07-02
"""

import os
import sys
import csv
import gzip
import io
import json
import time
import subprocess
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

try:
    import requests
except ImportError:
    sys.exit("FATAL: requests not installed. /usr/bin/python3 -m pip install requests")

# ----------------------------------------------------------------------
# Configuration
# ----------------------------------------------------------------------
BASE = "https://hist.databento.com/v0"
DATASET = "GLBX.MDP3"

OPT_PARENTS = ["EUU.OPT", "JPU.OPT", "GBU.OPT", "ADU.OPT", "CAU.OPT", "CHU.OPT"]
FUT_PARENTS = ["6E.FUT", "6J.FUT", "6B.FUT", "6A.FUT", "6C.FUT", "6S.FUT"]

HOME = Path.home()
# Env overrides let the SAME file run on the Mac (defaults) and in
# GitHub Actions (repo paths): G8_OPT_OUT_DIR / G8_OPT_STATE_FILE.
OUT_DIR = Path(os.environ.get("G8_OPT_OUT_DIR",
    HOME / "Documents" / "G8_options_pipeline" / "canonical"))
STATE_FILE = Path(os.environ.get("G8_OPT_STATE_FILE",
    HOME / "Documents" / "G8_options_pipeline" / "state.json"))
# Sibling of the canonical tree. A volume column on {ROOT}.csv would change
# those bytes even when stat_type 6 is absent, and that CSV is what the
# summary, the dashboard chain, and FXVOL open.
VOLUME_DIR = Path(os.environ.get("G8_OPT_VOL_DIR", OUT_DIR.parent / "volume_shadow"))
# Compressed Databento bodies. Default is outside the repo. Never commit.
RAW_DIR = Path(os.environ.get("G8_OPT_RAW_DIR",
    HOME / "Documents" / "G8_options_pipeline" / "raw"))
LOG_TAG = "CME-COLLECTOR"

COST_LIMIT_DAY_USD = 0.25
MAX_CATCHUP = 10
AVAILABILITY_MIN_UTC_HOUR = 3.5
RETRIES = 3
BACKOFF_S = [10, 30, 60]

STATS_FINGERPRINT = [
    "ts_recv", "ts_event", "rtype", "publisher_id", "instrument_id",
    "ts_ref", "price", "quantity", "sequence", "ts_in_delta",
    "stat_type", "channel_id", "update_action", "stat_flags", "symbol",
]

STAT_SETTLE = "3"
STAT_OI = "9"
STAT_VOLUME = "6"  # cleared volume, quantity column; shadow only (t186u)

CANON_HEADER = ["session", "root", "type", "symbol", "expiry",
                "right", "strike", "settle", "settle_flag", "oi"]
VOLUME_HEADER = ["session", "root", "type", "symbol", "expiry",
                 "right", "strike", "volume"]

MIN_OPT_SETTLES = 200
MIN_OPT_OI_ROWS = 50
MIN_FUT_SETTLES = 5

# ----------------------------------------------------------------------
# Infrastructure
# ----------------------------------------------------------------------

def get_api_key():
    key = os.environ.get("DATABENTO_API_KEY", "").strip()
    if not key:
        keyfile = HOME / ".databento_key"
        if keyfile.exists():
            key = keyfile.read_text().strip()
    if not key:
        fail("No API key: set DATABENTO_API_KEY or create ~/.databento_key")
    return key


def notify(msg):
    try:
        subprocess.run(
            ["osascript", "-e",
             f'display notification "{msg}" with title "{LOG_TAG}"'],
            timeout=10, check=False,
        )
    except Exception:
        pass


def fail(msg):
    # audit 2026-09-12: name the Databento budget block plainly instead of a raw 402
    if "402" in str(msg) and ("insufficient" in str(msg).lower() or "budget" in str(msg).lower()):
        msg = ("Databento HTTP 402 — presupuesto mensual agotado o límite por debajo del gasto del mes. "
               "Portal → Billing → Usage-based access → Manage: subir el monthly limit por encima del gasto. "
               "Sesiones pendientes se recuperan solas en el siguiente run. | " + str(msg))
    print(f"[{LOG_TAG}] FAIL: {msg}", file=sys.stderr)
    notify(f"FAIL: {msg}"[:400])
    sys.exit(1)


def api_get(auth, endpoint, params):
    """GET with retries. 200 and 206 are both success (206 = streamed)."""
    last_err = ""
    for attempt in range(RETRIES):
        try:
            r = requests.get(f"{BASE}/{endpoint}", params=params,
                             auth=auth, timeout=300)
        except requests.RequestException as e:
            last_err = f"network error: {e}"
            print(f"[{LOG_TAG}] attempt {attempt+1}: {last_err} — retrying")
            time.sleep(BACKOFF_S[min(attempt, len(BACKOFF_S)-1)])
            continue
        if r.status_code in (200, 206):
            return r
        if 500 <= r.status_code < 600:
            last_err = f"HTTP {r.status_code}"
            print(f"[{LOG_TAG}] attempt {attempt+1}: {last_err} on "
                  f"{endpoint} — retrying")
            time.sleep(BACKOFF_S[min(attempt, len(BACKOFF_S)-1)])
            continue
        fail(f"HTTP {r.status_code} on {endpoint}: {r.text[:300]}")
    fail(f"{endpoint} failed after {RETRIES} attempts ({last_err})")


def parse_db_ts(raw):
    raw = raw.strip().replace("Z", "")
    if "." in raw:
        head, frac = raw.split(".")
        raw = f"{head}.{frac[:6]}"
    return datetime.fromisoformat(raw).replace(tzinfo=timezone.utc)


def load_state():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {"last_success": None}


def save_state(state):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2))


def session_complete(session, out_dir=None):
    """A session is complete when OUT_DIR/YYYY-MM-DD/ holds a non-empty
    {ROOT}.csv for each of the 12 products. That is exactly what
    process_session writes (all 12 or nothing, after the sanity floors)."""
    day_dir = Path(out_dir or OUT_DIR) / str(session)
    header_len = len(",".join(CANON_HEADER))
    for parent in OPT_PARENTS + FUT_PARENTS:
        f = day_dir / f"{parent.split('.')[0]}.csv"
        try:
            if not f.is_file() or f.stat().st_size <= header_len + 2:
                return False
        except OSError:
            return False
    return True


def present_sessions(out_dir=None):
    """Sorted dates of complete sessions under OUT_DIR. Empty if missing."""
    root = Path(out_dir or OUT_DIR)
    if not root.is_dir():
        return []
    found = []
    for d in root.iterdir():
        if not d.is_dir():
            continue
        try:
            sess = date.fromisoformat(d.name)
        except ValueError:
            continue
        if session_complete(sess, root):
            found.append(sess)
    return sorted(found)


EXCEPTIONS_FILE = Path(__file__).resolve().parents[1] / "sources" / "cme_options_session_exceptions.json"


def excepted_session_reason(session, path=None):
    """Reason string if `session` is a registered incomplete session, else None (t491u).

    Never touches the sanity floors: a registered session is skipped whole (no download, no
    CSV, no zero, no copy from another day). Missing/bad file = no exceptions.
    """
    try:
        doc = json.loads(Path(path or EXCEPTIONS_FILE).read_text(encoding="utf-8"))
        for item in doc.get("sessions", []):
            if item.get("session") == str(session):
                return str(item.get("reason") or "excepción registrada")
    except (OSError, ValueError, AttributeError):
        pass
    return None


def prev_weekday(d):
    d = d - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def next_weekday(d):
    d = d + timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d

# ----------------------------------------------------------------------
# Guards
# ----------------------------------------------------------------------

def guard_availability(auth, session):
    r = api_get(auth, "metadata.get_dataset_range", {"dataset": DATASET})
    info = r.json()
    end_raw = info.get("end") or info.get("available_end", "")
    end_dt = parse_db_ts(end_raw)
    pub_day = next_weekday(session)   # OI publishes at next Globex open
    required = datetime(pub_day.year, pub_day.month, pub_day.day,
                        tzinfo=timezone.utc) + timedelta(
                            hours=AVAILABILITY_MIN_UTC_HOUR)
    print(f"available_end={end_dt.isoformat()}  required>={required.isoformat()}")
    if end_dt < required:
        print(f"[{LOG_TAG}] Session {session} not yet fully available. "
              f"Clean exit — retry window will catch it.")
        sys.exit(0)
    return end_dt


def guard_cost(auth, session, symbols, schema, end):
    start = str(session)
    r = api_get(auth, "metadata.get_cost", {
        "dataset": DATASET, "schema": schema,
        "symbols": ",".join(symbols), "stype_in": "parent",
        "start": start, "end": end,
    })
    return float(r.text.strip())

# ----------------------------------------------------------------------
# Data pulls (per product — v1.0.1)
# ----------------------------------------------------------------------

def raw_archive_name(schema, parent, start, end):
    """File name for one compressed response. No credentials."""
    def clean(value):
        return str(value).replace(":", "-").replace("/", "_")
    return "%s_%s_%s_%s.csv.gz" % (clean(schema), clean(parent), clean(start), clean(end))


def archive_raw_response(directory, schema, parent, start, end, content):
    """Gzip the exact timeseries body (t186u). content is bytes, never a secret."""
    if not isinstance(content, (bytes, bytearray)):
        raise TypeError("raw body must be bytes")
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    name = raw_archive_name(schema, parent, start, end)
    path = directory / name
    tmp = directory / (name + ".tmp")
    with gzip.open(tmp, "wb") as fh:
        fh.write(content)
    tmp.rename(path)
    print("[%s] raw archive %s (%d bytes)" % (LOG_TAG, name, len(content)))
    return path


def pull_csv_one(auth, schema, parent, start, end):
    r = api_get(auth, "timeseries.get_range", {
        "dataset": DATASET, "schema": schema,
        "symbols": parent, "stype_in": "parent",
        "start": start, "end": end,
        "encoding": "csv", "pretty_px": "true", "pretty_ts": "true",
        "map_symbols": "true",
    })
    archive_raw_response(RAW_DIR, schema, parent, start, end, r.content)
    return list(csv.DictReader(io.StringIO(r.text)))


def check_stats_fingerprint(rows, parent):
    if not rows:
        fail(f"statistics pull returned zero rows for {parent}")
    cols = list(rows[0].keys())
    if cols != STATS_FINGERPRINT:
        fail(f"SCHEMA CHANGE in statistics ({parent}): {cols}")


def build_definition_map(def_rows, parent):
    need = ["instrument_id", "strike_price", "expiration", "instrument_class"]
    if not def_rows:
        fail(f"definition pull returned zero rows for {parent}")
    cols = set(def_rows[0].keys())
    missing = [c for c in need if c not in cols]
    if missing:
        fail(f"SCHEMA CHANGE in definition ({parent}): missing {missing}")
    m = {}
    for row in def_rows:
        iclass = row["instrument_class"]
        if iclass not in ("C", "P", "F"):
            continue
        expiry = ""
        raw_exp = row.get("expiration", "")
        if raw_exp:
            try:
                expiry = str(parse_db_ts(raw_exp).date())
            except Exception:
                expiry = raw_exp[:10]
        strike = ""
        if iclass in ("C", "P"):
            strike = row.get("strike_price", "")
            if strike and "." in strike:
                strike = strike.rstrip("0").rstrip(".")
        m[row["instrument_id"]] = {
            "strike": strike,
            "expiry": expiry,
            "iclass": iclass,
            "symbol": row.get("symbol") or row.get("raw_symbol", ""),
        }
    return m

def _volume_quantity(quantity):
    """Cleared-volume quantity. Blank is unavailable (None), never 0."""
    if quantity is None:
        return None
    text = str(quantity).strip()
    if text == "":
        return None
    return text


def shadow_volume(volumes, instrument_id):
    """Empty string when this session has no stat_type 6. Does not invent 0."""
    if instrument_id not in volumes:
        return ""
    val = volumes[instrument_id]
    if val is None:
        return ""
    return val


def split_session_stats(stats, session_iso):
    """Settle, OI, and cleared volume for one ts_ref date. Other dates are dropped."""
    settles, ois, volumes = {}, {}, {}
    for row in stats:
        if row["ts_ref"][:10] != session_iso:
            continue
        iid = row["instrument_id"]
        if row["stat_type"] == STAT_SETTLE:
            settles[iid] = row
        elif row["stat_type"] == STAT_OI:
            ois[iid] = row
        elif row["stat_type"] == STAT_VOLUME:
            volumes[iid] = _volume_quantity(row.get("quantity"))
    return settles, ois, volumes


def contract_rows(settles, ois, volumes, dmap, parent, session_iso):
    """Canonical settle/OI rows plus a shadow volume row for the same contracts.

    The canonical dict has the pre-t186u keys only. Volume is a separate list.
    """
    root = parent.split(".")[0]
    is_opt = parent.endswith(".OPT")
    recs, vols, unknown = [], [], 0
    for iid, srow in settles.items():
        d = dmap.get(iid)
        if d is None:
            unknown += 1
            continue
        if is_opt and d["iclass"] not in ("C", "P"):
            continue
        if not is_opt and d["iclass"] != "F":
            continue
        symbol = d["symbol"] or srow["symbol"]
        right = d["iclass"] if is_opt else ""
        recs.append({
            "session": session_iso,
            "root": root,
            "type": "OPT" if is_opt else "FUT",
            "symbol": symbol,
            "expiry": d["expiry"],
            "right": right,
            "strike": d["strike"],
            "settle": srow["price"],
            "settle_flag": srow["stat_flags"],
            "oi": ois.get(iid, {}).get("quantity", ""),
        })
        vols.append({
            "session": session_iso,
            "root": root,
            "type": "OPT" if is_opt else "FUT",
            "symbol": symbol,
            "expiry": d["expiry"],
            "right": right,
            "strike": d["strike"],
            "volume": shadow_volume(volumes, iid),
        })
    return recs, vols, unknown


def write_csv(path, header, recs, lineterminator=None):
    """Atomic CSV write. Canonical files keep csv's default line ending."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = sorted(recs, key=lambda r: (r["expiry"], r["right"], _fnum(r["strike"])))
    tmp = path.with_name(path.name + ".tmp")
    kwargs = {}
    if lineterminator is not None:
        kwargs["lineterminator"] = lineterminator
    with tmp.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=header, **kwargs)
        writer.writeheader()
        writer.writerows(ordered)
    tmp.rename(path)


# ----------------------------------------------------------------------
# Session processing
# ----------------------------------------------------------------------

def process_session(auth, session):
    print(f"\n===== SESSION {session} =====")
    avail_end = guard_availability(auth, session)

    # Window end: publication day + 6h UTC, CAPPED at the dataset's live
    # available_end (minus a safety minute) — Databento 422s beyond it.
    pub_day = next_weekday(session)
    end_dt = datetime(pub_day.year, pub_day.month, pub_day.day,
                      tzinfo=timezone.utc) + timedelta(hours=6)
    cap = avail_end - timedelta(minutes=1)
    if end_dt > cap:
        end_dt = cap
    end = end_dt.strftime("%Y-%m-%dT%H:%M:%S")
    start = str(session)
    session_iso = str(session)

    all_parents = OPT_PARENTS + FUT_PARENTS
    total_cost = 0.0
    for schema in ("statistics", "definition"):
        c = guard_cost(auth, session, all_parents, schema, end)
        print(f"cost[{schema}] = ${c:.4f}")
        total_cost += c
    if total_cost > COST_LIMIT_DAY_USD:
        fail(f"cost guard: ${total_cost:.4f} > ${COST_LIMIT_DAY_USD}")

    products, oi_counts, is_opt_map, volume_rows = {}, {}, {}, {}
    for parent in all_parents:
        root = parent.split(".")[0]

        stats = pull_csv_one(auth, "statistics", parent, start, end)
        check_stats_fingerprint(stats, parent)
        defs = pull_csv_one(auth, "definition", parent, start, end)
        dmap = build_definition_map(defs, parent)

        settles, ois, volumes = split_session_stats(stats, session_iso)
        recs, vol_recs, unknown = contract_rows(
            settles, ois, volumes, dmap, parent, session_iso)
        n_oi = sum(1 for r in recs if r["oi"] not in ("", None))
        print(f"{root}: settles={len(recs)} oi={n_oi} "
              f"(unknown_defs={unknown})")
        if unknown > 100:
            fail(f"{root}: {unknown} instruments missing definitions — join broken")
        products[root] = recs
        volume_rows[root] = vol_recs
        oi_counts[root] = n_oi
        is_opt_map[root] = parent.endswith(".OPT")

    # Holiday detection BEFORE sanity: zero settles everywhere = no session
    total_settles = sum(len(r) for r in products.values())
    if total_settles == 0:
        print(f"[{LOG_TAG}] {session}: zero settles across all products — "
              f"CME holiday, skipping session cleanly.")
        return "HOLIDAY"

    for root, recs in products.items():
        n_oi = oi_counts[root]
        if is_opt_map[root] and (len(recs) < MIN_OPT_SETTLES
                                 or n_oi < MIN_OPT_OI_ROWS):
            fail(f"sanity: {root} settles={len(recs)} oi={n_oi} below floor")
        if not is_opt_map[root] and len(recs) < MIN_FUT_SETTLES:
            fail(f"sanity: {root} settles={len(recs)} below floor")

    day_dir = OUT_DIR / session_iso
    day_dir.mkdir(parents=True, exist_ok=True)
    vol_dir = VOLUME_DIR / session_iso
    for root, recs in sorted(products.items()):
        write_csv(day_dir / f"{root}.csv", CANON_HEADER, recs)
        write_csv(vol_dir / f"{root}.csv", VOLUME_HEADER, volume_rows[root],
                  lineterminator="\n")
    print(f"OK: wrote {len(products)} product files to {day_dir}")
    return True


def _fnum(s):
    try:
        return float(s)
    except (ValueError, TypeError):
        return 0.0

# ----------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------

def main():
    auth = (get_api_key(), "")

    if "--session" in sys.argv:
        target = date.fromisoformat(sys.argv[sys.argv.index("--session") + 1])
        process_session(auth, target)
        return

    today = datetime.now(timezone.utc).date()
    target = prev_weekday(today + timedelta(days=1))
    if target >= today:
        target = prev_weekday(today)

    # orden Sander 19-nov (t269u): pending sessions come from what already
    # exists in OUT_DIR (the private canonical/ the workflow pulls), not from
    # state.json. A complete session is never downloaded (or paid) again.
    state = load_state()
    done = [d for d in present_sessions() if d <= target]
    last = max(done) if done else prev_weekday(target)
    print(f"[{LOG_TAG}] complete sessions in canonical: {len(done)} "
          f"(last={last if done else 'none'})")

    pending, cur = [], last
    while cur < target and len(pending) < MAX_CATCHUP:
        cur = next_weekday(cur)
        pending.append(cur)
    if not pending:
        print(f"[{LOG_TAG}] up to date (last_success={last}). Nothing to do.")
        return
    print(f"[{LOG_TAG}] pending sessions: {[str(p) for p in pending]}")

    for sess in pending:
        reason = excepted_session_reason(sess)
        if reason:  # t491u: registered exception; nothing is downloaded, written or invented
            print(f"[{LOG_TAG}] {sess} incompleta ({reason}) — excepción registrada, se salta")
            continue
        if session_complete(sess):  # defensive: never pay for a session on disk
            print(f"[{LOG_TAG}] {sess} already complete in canonical — skip")
            continue
        result = process_session(auth, sess)
        state["last_success"] = str(sess)
        save_state(state)
        notify(f"Session {sess}: "
               f"{'holiday, skipped' if result == 'HOLIDAY' else 'captured OK'}")


if __name__ == "__main__":
    main()
