"""Lote 1 (24-dic-2026): §01 antes que el BIS, umbral exacto, fecha de la pata más vieja, CRD en partes, XCCY_OIS
retirado, ventana ACM y 10Y de Canadá. Sin red."""
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
for p in ("scripts", "scripts/tools"):
    sys.path.insert(0, str(ROOT / p))

import dashboard_alerts as DA  # noqa: E402
import g8step  # noqa: E402
import votes_ingest as V  # noqa: E402
from g8common import bis_bulk  # noqa: E402


class FloorThreshold(unittest.TestCase):
    """§02: página y Brief dan la misma etiqueta al mismo diferencial."""

    def test_brief_exact_boundaries(self):
        got = [DA.floor_badge(x) for x in (1.99, 2.0, 2.01, 9.99, 10.0, 10.01)]
        self.assertEqual(got, ["AMPLE", "AMPLE", "TIGHT", "TIGHT", "TIGHT", "PRESSURE"])
        self.assertEqual(DA.floor_badge((2.77 - 2.75) * 100), "AMPLE")

    def test_oldest_rates_date_reaches_brief_and_page(self):
        s = (ROOT / "scripts/dashboard_alerts.py").read_text(encoding="utf-8")
        html = (ROOT / "docs/index.html").read_text(encoding="utf-8")
        for k in ("rates_oldest", "rates_oldest_ccy", "rates_by_ccy"):
            self.assertIn('["%s"]' % k, s)
            self.assertIn("a.%s" % k, html)

    def test_page_strips_binary_noise_and_keeps_the_cuts(self):
        self.assertGreater((2.77 - 2.75) * 100, 2)
        clean = lambda a, b: round((a - b) * 100 * 1e4) / 1e4
        self.assertEqual(clean(2.77, 2.75), 2.0)
        self.assertGreater(clean(2.7701, 2.75), 2)
        html = (ROOT / "docs/index.html").read_text(encoding="utf-8")
        self.assertIn("return Math.round(x.v * 1e4) / 1e4;", html)
        self.assertRegex(html, r": last > 2  \?")


class Section01First(unittest.TestCase):
    def test_bis_after_the_rates_chain(self):
        s = (ROOT / ".github/workflows/daily_update.yml").read_text(encoding="utf-8")
        pos = lambda n: s.index("--name %s " % n)
        for core in ("acm_g8", "acm_nzd", "acm_chf", "real_yields", "eur_real", "jpy_real", "aud_nowcast"):
            for bis in ("bis_ocr", "bis_gb", "bis_jp", "bis_ch", "bis_au"):
                self.assertLess(pos(core), pos(bis))
        self.assertLess(pos("bis_au"), s.index("--ledger daily\n"))
        self.assertEqual(len(re.findall(r"--name bis_\w+ ", s)), 5)

    def test_breaker(self):
        calls = []

        class Ctx:
            def requests(self, **kw):
                calls.append(kw)
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"RUNNER_TEMP": d, "G8_BIS_BREAKER": "1"}):
            bis_bulk.api_requests(Ctx())
            bis_bulk.mark_api_down()
            bis_bulk.api_requests(Ctx())
        self.assertEqual(calls, [{"provider": "bis"}, {"provider": "bis", "max_attempts": 1}])
        self.assertIn("G8_BIS_BREAKER: '1'", (ROOT / ".github/workflows/daily_update.yml").read_text(encoding="utf-8"))

    def test_breaker_is_off_unless_the_workflow_asks_for_it(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"RUNNER_TEMP": d}):
            os.environ.pop("G8_BIS_BREAKER", None)
            bis_bulk.mark_api_down()
            self.assertFalse(bis_bulk.api_is_down())
            self.assertEqual(os.listdir(d), [])


class AcmWindow(unittest.TestCase):
    def _w(self, d, name, days):
        p = os.path.join(d, name)
        Path(p).write_text("DATE,Y10_FIT,RNY10,TP10,QUALITY\n" + "".join("%s,3.0,2.0,1.0,ACM_K3_268m\n" % x for x in days))
        return p

    def _run(self, old_days, new_days):
        with tempfile.TemporaryDirectory() as root:
            path = self._w(root, "ACM_G8_EUR.csv", old_days)
            g = g8step.Guard(root)
            try:
                self._w(root, "ACM_G8_EUR.csv", new_days)
                restored, _, kept = g.reconcile(g8step.OK)
                return Path(path).read_text().count("ACM_K3"), restored, kept
            finally:
                g.close()

    def test_rerun_without_new_data_keeps_the_full_file_and_is_not_an_incident(self):
        days = ["202112%02d" % x for x in range(20, 31)]
        self.assertEqual(self._run(days, days[1:]), (11, [], []))

    def test_real_losses_are_still_incidents(self):
        days = ["202112%02d" % x for x in range(20, 31)]
        for new in (days[:4] + days[5:], days[7:], days[:-1]):      # hueco interior · recorte grande · retroceso
            n, restored, _ = self._run(days, new)
            self.assertEqual(n, 11)
            self.assertEqual(len(restored), 1)


class MailReader(unittest.TestCase):
    SES = "2026-12-23"

    def _crd(self, drop=()):
        bar = V.expected_bar_close_ms(__import__("datetime").date.fromisoformat(self.SES))
        ccy = ["USD", "EUR", "GBP", "JPY", "AUD", "NZD", "CAD", "CHF"]
        out = []
        for i in range(4):
            if i + 1 in drop:
                continue
            f = "".join("|CRD_%s_STATE=%s" % (c, "SANO") for c in ccy[2 * i:2 * i + 2])
            out.append({"id": "m%d" % i, "date": "2026-12-23T22:01:00Z", "body":
                        "G8|SCHEMA=1|MODULE=CRD_G8|SCRIPT_VERSION=1.2.0|ALERT_VERSION=3|TRANSPORT=G8_PARTS_V1|TRANSPORT_REV=1.3"
                        "|BAR_CLOSE_MS=%d|SENT_MS=%d|SNAPSHOT_ID=S1|MESSAGE_ID=S1:P%d|PART=%d|PARTS=4|BATCH_STATUS=DATA%s"
                        % (bar, bar + 1000, i + 1, i + 1, f)})
        return out

    def test_crd_in_parts_keeps_the_eight_states(self):
        rows = [r for r in V.rows_from_messages(self._crd(), self.SES, False) if r["script"] == "CRD_G8"]
        self.assertEqual(len(rows), 8)
        self.assertEqual({r["estado"] for r in rows}, {"SANO"})
        self.assertEqual({r["voto"] for r in rows}, {"0"})
        self.assertEqual({str(r["parts_received"]) for r in rows}, {"4"})

    def test_crd_with_a_missing_part_is_not_a_reading(self):
        rows = [r for r in V.rows_from_messages(self._crd(drop=(2,)), self.SES, True) if r["script"] == "CRD_G8"]
        self.assertNotIn("SANO", {r["estado"] for r in rows})

    def test_xccy_ois_retired_only_from_the_23rd(self):
        names = lambda d: {r["script"] for r in V.missing_rows(__import__("datetime").date.fromisoformat(d))}
        self.assertIn("XCCY_OIS_SHADOW", names("2026-12-22"))
        self.assertNotIn("XCCY_OIS_SHADOW", names("2026-12-23"))


class CanadaTenYear(unittest.TestCase):
    def test_nominal_is_the_ten_year(self):
        s = (ROOT / "scripts/real_yields_g8.py").read_text(encoding="utf-8")
        body = s[s.index("def build_cad():"):s.index("def build_aud():")]
        self.assertRegex(body, r'nom = fetch_valet_group\("bond_yields_benchmark", "BD\.CDN\.10YR\.DQ\.YLD"\)')
        self.assertRegex(body, r'BE_NOMINAL_LEG\["CAD"\] = .*BD\.CDN\.LONG\.DQ\.YLD')


if __name__ == "__main__":
    unittest.main()
