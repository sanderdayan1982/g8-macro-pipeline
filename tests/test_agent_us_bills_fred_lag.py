"""2026-12-22 · FRED DGS* HTTP 200 with a stale tail must not hide newer official Treasury dates.

Sin red. FRED sigue siendo el histórico primario. Si la curva par diaria del Tesoro trae fechas
estrictamente posteriores a max(FRED), se anexan esas observaciones oficiales (sin _FFILL ni
fechas inventadas). Si el suplemento Treasury falla, se publica FRED y el paso no se rompe.
Si FRED ya alcanza o supera la fecha máxima Treasury, no se pisa ningún valor FRED.
"""
import os
import sys
import unittest
from datetime import datetime, timedelta

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.dirname(__file__))

import fetch_us_bills as USB  # noqa: E402
import fetcher_harness as H  # noqa: E402


FILES = ["US_BILL_3M.csv", "US_BILL_6M.csv", "US_BILL_1Y.csv", "US_BILL_2Y.csv"]
IDS = {"DGS3MO": "US_BILL_3M.csv", "DGS6MO": "US_BILL_6M.csv", "DGS1": "US_BILL_1Y.csv", "DGS2": "US_BILL_2Y.csv"}
COLS = {"3 Mo": "US_BILL_3M.csv", "6 Mo": "US_BILL_6M.csv", "1 Yr": "US_BILL_1Y.csv", "2 Yr": "US_BILL_2Y.csv"}
# Official Treasury Daily Par Yield Curve, checked 2026-12-22:
# https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/2026/all?type=daily_treasury_yield_curve
FRED_TAIL = {
    "US_BILL_3M.csv": [("20261216", 4.39), ("20261217", 4.40), ("20261218", 4.42)],
    "US_BILL_6M.csv": [("20261216", 4.58), ("20261217", 4.60), ("20261218", 4.61)],
    "US_BILL_1Y.csv": [("20261216", 4.69), ("20261217", 4.73), ("20261218", 4.74)],
    "US_BILL_2Y.csv": [("20261216", 4.71), ("20261217", 4.81), ("20261218", 4.81)],
}
TREASURY_1221 = {
    "US_BILL_3M.csv": 4.45,
    "US_BILL_6M.csv": 4.65,
    "US_BILL_1Y.csv": 4.76,
    "US_BILL_2Y.csv": 4.86,
}
NOW = datetime(2026, 12, 22, 21, 51, 0)


def _bdays(start, end):
    day = datetime.strptime(start, "%Y%m%d")
    last = datetime.strptime(end, "%Y%m%d")
    out = []
    while day <= last:
        if day.weekday() < 5:
            out.append(day.strftime("%Y%m%d"))
        day += timedelta(days=1)
    return out


def _history(file_name, last_date="20261218"):
    """Historia sintética suficiente para que ingest no rechace por cobertura."""
    tail = {d: v for d, v in FRED_TAIL[file_name]}
    base = FRED_TAIL[file_name][0][1]
    rows = []
    for d in _bdays("20261001", last_date):
        rows.append((d, tail.get(d, base)))
    return rows


def _ohlcv(rows):
    lines = ["DATE,OPEN,HIGH,LOW,CLOSE,VOLUME"]
    for d, v in rows:
        s = "%.4f" % float(v)
        lines.append("%s,%s,%s,%s,%s,0" % (d, s, s, s, s))
    return ("\n".join(lines) + "\n").encode()


def _treasury_csv(year, data):
    look = {f: dict(data[f]) for f in FILES}
    dates = sorted({d for f in FILES for d, _ in data[f] if d.startswith(str(year))})
    lines = ['Date,"1 Mo","1.5 Month","2 Mo","3 Mo","4 Mo","6 Mo","1 Yr","2 Yr","3 Yr","5 Yr","7 Yr","10 Yr","20 Yr","30 Yr"']
    for d in reversed(dates):
        mdY = "%s/%s/%s" % (d[4:6], d[6:8], d[:4])
        vals = {c: look[f].get(d, "") for c, f in COLS.items()}
        lines.append(",".join([
            mdY, "", "", "",
            "" if vals["3 Mo"] == "" else "%.2f" % float(vals["3 Mo"]),
            "",
            "" if vals["6 Mo"] == "" else "%.2f" % float(vals["6 Mo"]),
            "" if vals["1 Yr"] == "" else "%.2f" % float(vals["1 Yr"]),
            "" if vals["2 Yr"] == "" else "%.2f" % float(vals["2 Yr"]),
            "", "", "", "", "", "",
        ]))
    return ("\n".join(lines) + "\n").encode()


def _serve(fred, treasury=None, treasury_status=200):
    def serve(url):
        if "home.treasury.gov" in url:
            if treasury_status == "RAISE":
                return "RAISE", b""
            if treasury_status != 200:
                return treasury_status, b"treasury unavailable"
            year = int(url.split("daily-treasury-rates.csv/")[1].split("/")[0])
            return 200, _treasury_csv(year, treasury)
        sid = url.split("id=")[1].split("&")[0]
        return 200, H.fred_csv(fred[IDS[sid]], series=sid)
    return serve


class MergeHelpers(unittest.TestCase):
    def test_appends_only_strictly_newer_valid_treasury_dates(self):
        fred = [("20261217", 4.40), ("20261218", 4.42)]
        treasury = [
            ("20261218", 9.99),          # overlap: must not overwrite FRED
            ("20261219", 4.43),          # Saturday: allowed only if Treasury published it; still date > fred_max
            ("20261221", 4.45),
            ("20261222", float("nan")),  # invalid
        ]
        merged = USB.supplement_fred_with_treasury(fred, treasury, "3M")
        self.assertEqual(merged[0], ("20261217", 4.40))
        self.assertEqual(merged[1], ("20261218", 4.42))
        self.assertEqual(merged[-1], ("20261221", 4.45))
        self.assertNotIn(("20261218", 9.99), merged)
        self.assertEqual([d for d, _ in merged], sorted(d for d, _ in merged))
        self.assertEqual(len({d for d, _ in merged}), len(merged))

    def test_rejects_out_of_range_and_implausible_jump(self):
        fred = [("20261218", 4.42)]
        treasury = [("20261221", 99.0), ("20261222", 4.45)]
        merged = USB.supplement_fred_with_treasury(fred, treasury, "3M")
        self.assertEqual(merged, [("20261218", 4.42), ("20261222", 4.45)])

    def test_noop_when_fred_matches_or_exceeds_treasury(self):
        fred = [("20261218", 4.42), ("20261221", 4.44)]
        treasury = [("20261218", 4.42), ("20261221", 4.45)]
        merged = USB.supplement_fred_with_treasury(fred, treasury, "3M")
        self.assertEqual(merged, fred)


class FetchLag(unittest.TestCase):
    def setUp(self):
        self.roots = []

    def tearDown(self):
        import shutil
        for r in self.roots:
            shutil.rmtree(r, ignore_errors=True)

    def _published(self, last_date="20261218"):
        content = {f: _ohlcv(_history(f, last_date=last_date)) for f in FILES}
        root = H.make_root(content)
        self.roots.append(root)
        return root, content

    def _run(self, serve, root):
        clock = H.Clock((NOW - datetime(1970, 1, 1)).total_seconds())
        return H.run_new("fetch_us_bills", serve, root, now=NOW, clock=clock)

    def test_stale_fred_is_supplemented_with_treasury_20261221(self):
        fred = {f: _history(f, last_date="20261218") for f in FILES}
        treasury = {f: list(fred[f]) + [("20261221", TREASURY_1221[f])] for f in FILES}
        root, _content = self._published("20261218")
        rc, calls, _clock = self._run(_serve(fred, treasury), root)
        self.assertEqual(rc, 0)
        self.assertTrue(any("fredgraph" in c for c in calls))
        self.assertTrue(any("home.treasury.gov" in c for c in calls))
        for f in FILES:
            body = H.read(root, f).decode().replace("\r\n", "\n")
            lines = body.strip().splitlines()
            self.assertEqual(lines[0], "DATE,OPEN,HIGH,LOW,CLOSE,VOLUME")
            parsed = []
            for line in lines[1:]:
                d, o, h, l, c, v = line.split(",")
                self.assertEqual((o, h, l, c, v), (c, c, c, c, "0"))
                self.assertRegex(d, r"^\d{8}$")
                self.assertRegex(c, r"^-?\d+\.\d{4}$")
                parsed.append((d, c))
            self.assertEqual(parsed, sorted(parsed))
            self.assertEqual(len({d for d, _ in parsed}), len(parsed))
            by_date = dict(parsed)
            self.assertEqual(by_date["20261218"], "%.4f" % FRED_TAIL[f][-1][1])
            self.assertEqual(parsed[-1][0], "20261221")
            self.assertEqual(parsed[-1][1], "%.4f" % TREASURY_1221[f])
            self.assertNotIn("20261219", by_date)  # Saturday: no _FFILL
            self.assertNotIn("20261220", by_date)  # Sunday: no invented session
            for d, v in fred[f]:
                self.assertEqual(by_date[d], "%.4f" % v)

    def test_treasury_supplement_failure_keeps_fred(self):
        fred = {f: _history(f, last_date="20261218") for f in FILES}
        root, content = self._published("20261218")
        rc, calls, _clock = self._run(_serve(fred, treasury=None, treasury_status=503), root)
        self.assertEqual(rc, 0)
        self.assertTrue(any("fredgraph" in c for c in calls))
        self.assertTrue(any("home.treasury.gov" in c for c in calls))
        for f in FILES:
            body = H.read(root, f).decode().replace("\r\n", "\n")
            last = body.strip().splitlines()[-1]
            self.assertTrue(last.startswith("20261218,"), last)
            self.assertIn("%.4f" % FRED_TAIL[f][-1][1], last)
            self.assertNotIn("20261221", body)

    def test_treasury_supplement_timeout_keeps_fred(self):
        fred = {f: _history(f, last_date="20261218") for f in FILES}
        root, _content = self._published("20261218")
        rc, _calls, _clock = self._run(_serve(fred, treasury=None, treasury_status="RAISE"), root)
        self.assertEqual(rc, 0)
        for f in FILES:
            last = H.read(root, f).decode().strip().splitlines()[-1]
            self.assertTrue(last.startswith("20261218,"), last)

    def test_fred_already_current_does_not_overwrite_with_treasury(self):
        fred = {f: _history(f, last_date="20261218") + [("20261221", FRED_TAIL[f][-1][1])] for f in FILES}
        # Treasury has the same max date but a different print: FRED value must win.
        treasury = {f: list(_history(f, last_date="20261218")) + [("20261221", TREASURY_1221[f])] for f in FILES}
        root, _content = self._published("20261218")
        rc, _calls, _clock = self._run(_serve(fred, treasury), root)
        self.assertEqual(rc, 0)
        for f in FILES:
            body = H.read(root, f).decode().replace("\r\n", "\n")
            last = body.strip().splitlines()[-1]
            self.assertTrue(last.startswith("20261221,"), last)
            self.assertIn("%.4f" % FRED_TAIL[f][-1][1], last)
            self.assertNotIn("%.4f" % TREASURY_1221[f], last)

    def test_fred_ahead_of_treasury_keeps_fred_tail(self):
        fred = {f: _history(f, last_date="20261218") + [("20261221", 4.50)] for f in FILES}
        treasury = {f: _history(f, last_date="20261218") for f in FILES}
        root, _content = self._published("20261218")
        rc, _calls, _clock = self._run(_serve(fred, treasury), root)
        self.assertEqual(rc, 0)
        for f in FILES:
            last = H.read(root, f).decode().strip().splitlines()[-1]
            self.assertEqual(last, "20261221,4.5000,4.5000,4.5000,4.5000,0")


if __name__ == "__main__":
    unittest.main()
