"""t639u (12-dic-2026): respaldo oficial RBNZ para la B2 y NZD_IIB_2025 fuera de la vigilancia de descarga.

Test nuevo (no modifica ninguno existente). Sin red: la descarga se sustituye por dobles.
"""
import csv
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import fetch_nzd_b2 as B  # noqa: E402

XLSX = b"PK\x03\x04fake-xlsx"
HTML = b"<!doctype html><html>backup</html>"


class _FakeFetch(object):
    def __init__(self, body=None, exc=None):
        self.body, self.exc, self.calls = body, exc, []

    def get(self, url, headers=None, timeout=90, **kw):
        self.calls.append((url, dict(headers or {})))
        if self.exc is not None:
            raise self.exc
        return self.body


class _Res(object):
    status = 403
    cls = "FAIL_ACCESS"
    detail = "403"
    url = "https://backup.rbnz.govt.nz/files/hb2-daily-close.xlsx"

    def record(self):
        return {}


class T639uBackup(unittest.TestCase):
    def setUp(self):
        self._dl, self._fetch = B.download_xlsx, B._fetch

    def tearDown(self):
        B.download_xlsx, B._fetch = self._dl, self._fetch

    def _primary(self, body=None, exc=None):
        def dl(url):
            if exc is not None:
                raise exc
            return body
        B.download_xlsx = dl

    def test_primary_ok_never_touches_backup(self):
        self._primary(body=XLSX)
        fake = _FakeFetch(body=XLSX)
        B._fetch = lambda: fake
        content, via = B.download_b2()
        self.assertEqual((content, via), (XLSX, "principal"))
        self.assertEqual(fake.calls, [])

    def test_primary_403_uses_official_backup(self):
        self._primary(exc=RuntimeError("FAIL_ACCESS: 403"))
        fake = _FakeFetch(body=XLSX)
        B._fetch = lambda: fake
        content, via = B.download_b2()
        self.assertEqual((content, via), (XLSX, "respaldo_rbnz"))
        self.assertEqual([u for u, _ in fake.calls], [B.BACKUP_URL])
        self.assertTrue(B.BACKUP_URL.startswith("https://backup.rbnz.govt.nz/"))

    def test_primary_html_is_not_b2(self):
        self._primary(body=HTML)
        fake = _FakeFetch(body=XLSX)
        B._fetch = lambda: fake
        self.assertEqual(B.download_b2()[1], "respaldo_rbnz")

    def test_both_fail_raises_and_writes_nothing(self):
        self._primary(exc=RuntimeError("FAIL_ACCESS: 403"))
        B._fetch = lambda: _FakeFetch(body=HTML)
        with self.assertRaises(RuntimeError):
            B.download_b2()
        B._fetch = lambda: _FakeFetch(exc=B.macfetch.FetchError(_Res()))
        with self.assertRaises(RuntimeError):
            B.download_b2()

    def test_series_map_unchanged(self):
        self.assertEqual(B.SERIES_MAP["INM.DB03.NZZV"], "NZD_BILL_90D.csv")
        self.assertEqual(B.SERIES_MAP["INM.DG110.NZZCF"], "NZD_BOND_10Y.csv")
        self.assertEqual(B.SERIES_MAP["INM.DN.NZK"], "NZD_CASH_ON.csv")


class T639uIib2025(unittest.TestCase):
    def test_matured_iib_2025_has_no_watched_download(self):
        with open(os.path.join(ROOT, "sources", "freshness_outputs.csv"), encoding="utf-8") as fh:
            outs = {r["file"]: r for r in csv.DictReader(fh)}
        row = outs["NZD_IIB_2025.csv"]
        self.assertEqual(row["rule_id"], "NZ_IIB_2025")
        self.assertEqual(row["sources"], "")
        for live in ("NZD_IIB_2030.csv", "NZD_IIB_2035.csv", "NZD_IIB_2040.csv", "NZD_IIB_2050.csv"):
            self.assertEqual(outs[live]["sources"], "mac:NZ-B2/nzd")


if __name__ == "__main__":
    unittest.main()
