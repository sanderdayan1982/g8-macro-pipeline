"""2026-12-19 · FRED fredgraph 403: respaldos oficiales Treasury (US bills) y NY Fed (SOFR).

Sin red. Comprueba parseo, esquema OHLCV, y que un 403 de FRED publica desde la fuente primaria
oficial sin cambiar unidades ni fechas. Si ambas fuentes fallan, el CSV publicado se conserva.
"""
import json
import os
import sys
import unittest
from datetime import datetime, timedelta

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.dirname(__file__))

import fetch_sofr as SOFR  # noqa: E402
import fetch_us_bills as USB  # noqa: E402
import fetcher_harness as H  # noqa: E402
from test_lote3b_fetchers import us_serve  # noqa: E402


def _require_yyyymmdd(testcase, value):
    testcase.assertIsInstance(value, str)
    testcase.assertRegex(value, r"^\d{8}$")
    parsed = datetime.strptime(value, "%Y%m%d")
    testcase.assertEqual(value, parsed.strftime("%Y%m%d"))
    return value


def _next_bd(yyyymmdd):
    day = datetime.strptime(yyyymmdd, "%Y%m%d") + timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day.strftime("%Y%m%d")


def _clock_on(yyyymmdd):
    day = datetime.strptime(yyyymmdd, "%Y%m%d")
    return datetime(day.year, day.month, day.day, 21, 51, 0)


TREASURY_SAMPLE = """Date,"1 Mo","1.5 Month","2 Mo","3 Mo","4 Mo","6 Mo","1 Yr","2 Yr","3 Yr","5 Yr","7 Yr","10 Yr","20 Yr","30 Yr"
12/18/2026,4.31,4.35,4.44,4.42,4.52,4.61,4.74,4.81,4.82,4.82,4.88,4.98,5.41,5.37
12/17/2026,4.31,4.34,4.44,4.40,4.52,4.60,4.73,4.81,4.81,4.82,4.89,4.99,5.41,5.38
12/16/2026,4.30,4.34,4.40,4.39,4.50,4.58,4.69,4.71,4.70,4.73,4.80,4.90,5.33,5.30
"""

NYFED_SAMPLE = {
    "refRates": [
        {"effectiveDate": "2026-12-17", "type": "SOFR", "percentRate": 4.17},
        {"effectiveDate": "2026-12-16", "type": "SOFR", "percentRate": 4.18},
        {"effectiveDate": "2026-12-15", "type": "SOFR", "percentRate": 4.20},
    ]
}


class Parsers(unittest.TestCase):
    def test_treasury_columns_and_iso_dates(self):
        rows = USB.parse_treasury_csv(TREASURY_SAMPLE, "3 Mo")
        self.assertEqual(rows[-1], ("20261218", 4.42))
        self.assertEqual(USB.parse_treasury_csv(TREASURY_SAMPLE, "6 Mo")[-1], ("20261218", 4.61))
        self.assertEqual(USB.parse_treasury_csv(TREASURY_SAMPLE, "1 Yr")[-1], ("20261218", 4.74))
        self.assertEqual(USB.parse_treasury_csv(TREASURY_SAMPLE, "2 Yr")[-1], ("20261218", 4.81))
        self.assertEqual([r[0] for r in rows], ["20261216", "20261217", "20261218"])

    def test_treasury_missing_column_is_loud(self):
        with self.assertRaises(ValueError):
            USB.parse_treasury_csv(TREASURY_SAMPLE, "9 Mo")
        with self.assertRaises(ValueError):
            USB.parse_treasury_csv("not,a,curve\n", "3 Mo")

    def test_nyfed_sofr_schema(self):
        rows = SOFR.parse_nyfed_sofr(NYFED_SAMPLE)
        self.assertEqual(rows, [("20261215", 4.20), ("20261216", 4.18), ("20261217", 4.17)])
        self.assertEqual(SOFR.parse_nyfed_sofr(json.dumps(NYFED_SAMPLE)), rows)

    def test_nyfed_missing_refrates_is_loud(self):
        with self.assertRaises(ValueError):
            SOFR.parse_nyfed_sofr({"rates": []})

    def test_render_csv_schema_unchanged(self):
        blob = USB.render_csv([("20261218", 4.42)])
        self.assertEqual(blob.replace(b"\r\n", b"\n"),
                         b"DATE,OPEN,HIGH,LOW,CLOSE,VOLUME\n20261218,4.4200,4.4200,4.4200,4.4200,0\n")
        self.assertEqual(SOFR.render_csv([("20261217", 4.17)]).replace(b"\r\n", b"\n"),
                         b"DATE,OPEN,HIGH,LOW,CLOSE,VOLUME\n20261217,4.1700,4.1700,4.1700,4.1700,0\n")


class FallbackFetch(unittest.TestCase):
    def setUp(self):
        self.roots = []

    def tearDown(self):
        import shutil
        for r in self.roots:
            shutil.rmtree(r, ignore_errors=True)

    def _root(self, files):
        r = H.make_root(files)
        self.roots.append(r)
        return r

    def test_us_bills_fred_403_uses_treasury(self):
        files = ["US_BILL_3M.csv", "US_BILL_6M.csv", "US_BILL_1Y.csv", "US_BILL_2Y.csv"]
        content = {}
        for f in files:
            with open(os.path.join(ROOT, "data", f), "rb") as fh:
                content[f] = fh.read()
        live = {}
        for f in files:
            live[f] = []
            for line in content[f].decode().splitlines()[1:]:
                d, _o, _h, _l, c, _v = line.split(",")
                live[f].append((_require_yyyymmdd(self, d), c))
            self.assertTrue(live[f], f)
        extra_day = _next_bd(max(live[f][-1][0] for f in files))
        extra_vals = {"US_BILL_3M.csv": "4.42", "US_BILL_6M.csv": "4.61",
                      "US_BILL_1Y.csv": "4.74", "US_BILL_2Y.csv": "4.81"}
        data = {}
        now = _clock_on(extra_day)
        lo = (now - timedelta(days=365 * 5)).strftime("%Y%m%d")
        for f in files:
            data[f] = [r for r in live[f] if r[0] >= lo] + [(extra_day, extra_vals[f])]
        base = us_serve(data)

        def serve(url):
            if "fredgraph" in url:
                return 403, b"Access Denied"
            return base(url)

        root = self._root(content)
        clock = H.Clock((now - datetime(1970, 1, 1)).total_seconds())
        rc, calls, _clock = H.run_new("fetch_us_bills", serve, root, now=now, clock=clock)
        self.assertEqual(rc, 0, "fallback Treasury should publish")
        self.assertTrue(any("fredgraph" in c for c in calls))
        self.assertTrue(any("home.treasury.gov" in c for c in calls))
        for f in files:
            body = H.read(root, f).decode()
            self.assertIn("DATE,OPEN,HIGH,LOW,CLOSE,VOLUME", body.splitlines()[0])
            last = body.strip().splitlines()[-1]
            self.assertTrue(last.startswith(extra_day + ","), last)
            self.assertIn(extra_vals[f], last)
        latest = json.load(open(os.path.join(root, "data", "_ingest", "latest", "actions__fetch_us_bills.json")))
        self.assertTrue(any(e.get("kind") == "DEGRADED" for e in latest.get("errors") or []), latest)

    def test_us_bills_both_sources_fail_keeps_published(self):
        files = ["US_BILL_3M.csv", "US_BILL_6M.csv", "US_BILL_1Y.csv", "US_BILL_2Y.csv"]
        content = {}
        for f in files:
            with open(os.path.join(ROOT, "data", f), "rb") as fh:
                content[f] = fh.read()
        root = self._root(content)
        now = datetime(2026, 12, 19, 21, 51, 0)
        clock = H.Clock((now - datetime(1970, 1, 1)).total_seconds())
        rc, _calls, _clock = H.run_new("fetch_us_bills", lambda url: (403, b"denied"), root,
                                       now=now, clock=clock)
        self.assertEqual(rc, 1)
        for f in files:
            self.assertEqual(H.read(root, f), content[f])

    def test_sofr_fred_403_uses_nyfed(self):
        with open(os.path.join(ROOT, "data", "SOFR.csv"), "rb") as fh:
            published = fh.read()
        live = []
        for line in published.decode().splitlines()[1:]:
            d, _o, _h, _l, c, _v = line.split(",")
            live.append((_require_yyyymmdd(self, d), float(c)))
        self.assertTrue(live)
        now = _clock_on(live[-1][0])
        lo = (now - timedelta(days=365 * 5)).strftime("%Y%m%d")
        window = [r for r in live if r[0] >= lo]

        def serve(url):
            if "fredgraph" in url:
                return 403, b"Access Denied"
            if "markets.newyorkfed.org" in url:
                payload = {"refRates": [
                    {"effectiveDate": "%s-%s-%s" % (d[:4], d[4:6], d[6:]), "type": "SOFR", "percentRate": v}
                    for d, v in reversed(window)
                ]}
                return 200, json.dumps(payload).encode()
            return 404, b"no"

        root = self._root({"SOFR.csv": published})
        clock = H.Clock((now - datetime(1970, 1, 1)).total_seconds())
        rc, calls, _clock = H.run_new("fetch_sofr", serve, root, now=now, clock=clock)
        self.assertEqual(rc, 0)
        self.assertTrue(any("fredgraph" in c for c in calls))
        self.assertTrue(any("markets.newyorkfed.org" in c for c in calls))
        body = H.read(root, "SOFR.csv").decode().strip().splitlines()
        self.assertEqual(body[0], "DATE,OPEN,HIGH,LOW,CLOSE,VOLUME")
        self.assertTrue(body[-1].startswith(window[-1][0] + ","))
        latest = json.load(open(os.path.join(root, "data", "_ingest", "latest", "actions__fetch_sofr.json")))
        self.assertTrue(any(e.get("kind") == "DEGRADED" for e in latest.get("errors") or []), latest)

    def test_sofr_both_sources_fail_keeps_published(self):
        with open(os.path.join(ROOT, "data", "SOFR.csv"), "rb") as fh:
            published = fh.read()
        root = self._root({"SOFR.csv": published})
        now = datetime(2026, 12, 19, 21, 51, 0)
        clock = H.Clock((now - datetime(1970, 1, 1)).total_seconds())
        rc, _calls, _clock = H.run_new("fetch_sofr", lambda url: (403, b"denied"), root,
                                       now=now, clock=clock)
        self.assertEqual(rc, 1)
        self.assertEqual(H.read(root, "SOFR.csv"), published)


if __name__ == "__main__":
    unittest.main()
