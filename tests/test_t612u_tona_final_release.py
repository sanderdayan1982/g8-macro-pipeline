"""t607u/t612u (8-dic-2026): TONA — complemento con el fichero oficial «Final results» del BoJ para los días que la
API Time-Series aún no trae (la API va un día hábil por detrás de la publicación del BoJ). Sin red."""
import csv
import io
import json
import os
import shutil
import sys
import unittest
from datetime import datetime

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.dirname(__file__))

import fetcher_harness as H  # noqa: E402


def final_xlsx(month_name, day, weekday, avg, kind="Final results"):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "コール"
    ws.append(["Financial Markets Department ", None, None, "日本銀行金融市場局"])
    ws.append(["Bank of Japan"])
    ws.append(["Uncollateralized Overnight Call Rate for %s %d (%s) (%s)" % (month_name, day, weekday, kind)])
    ws.append([None, None, "（％）"])
    ws.append([None, "平均\nAverage", avg])
    ws.append([None, "最高\nMaximum", avg + 0.05])
    ws.append([None, "最低\nMinimum", avg - 0.02])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


class TonaFinalRelease(unittest.TestCase):
    def setUp(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("fetch_tona_t612u", os.path.join(ROOT, "scripts", "fetch_tona.py"))
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)

    def test_candidates_are_weekdays_after_api_and_before_today_jst(self):
        # martes 8-dic 03:17 UTC (12:17 JST): la API acaba el viernes 4-dic → falta el lunes 7-dic, no el 8 (sale el 9)
        c = self.mod.final_release_candidates("20261204", datetime(2026, 12, 8, 3, 17))
        self.assertEqual(c, ["20261207"])
        # lunes 22:00 UTC = martes 07:00 JST: «hoy» en JST es martes → candidato el lunes
        self.assertEqual(self.mod.final_release_candidates("20261204", datetime(2026, 12, 7, 22, 0)), ["20261207"])
        self.assertEqual(self.mod.final_release_candidates("20261207", datetime(2026, 12, 8, 3, 17)), [])
        # nunca más allá de FINAL_LOOKBACK_DAYS naturales
        far = self.mod.final_release_candidates("20250101", datetime(2026, 12, 8, 3, 17))
        self.assertTrue(all(d >= "20261128" for d in far) and len(far) <= self.mod.FINAL_LOOKBACK_DAYS)

    def test_parse_final_release_reads_average_and_checks_date_and_kind(self):
        self.assertEqual(self.mod.parse_final_release(final_xlsx("December", 7, "Mon", 1.227), "20261207"), 1.227)
        self.assertIsNone(self.mod.parse_final_release(final_xlsx("December", 4, "Fri", 1.227), "20261207"))
        self.assertIsNone(self.mod.parse_final_release(final_xlsx("December", 7, "Mon", 1.227, "Provisional results"), "20261207"))
        self.assertIsNone(self.mod.parse_final_release(b'{"STATUS": 200}', "20261207"))
        # «December 1» no debe aceptar el fichero del «December 17»
        self.assertIsNone(self.mod.parse_final_release(final_xlsx("December", 17, "Thu", 1.2), "20261201"))

    def test_end_to_end_api_behind_gets_day_from_final_release(self):
        rows = H.repo_rows("TONA.csv")
        lo = (H.NOW.replace(year=H.NOW.year - 5)).strftime("%Y%m") + "01"
        api_rows = [r for r in rows if r[0] >= lo]
        cut = self.mod.final_release_candidates("00000000", H.NOW)[-1]     # el último día con final ya publicado
        api_rows = [r for r in api_rows if r[0] < cut]                     # la API va un día hábil por detrás
        last = api_rows[-1][0]
        body = boj_json_lu(api_rows, "20991231")
        repo_csv = self.mod.render_csv([(d, float(v)) for d, v in api_rows])
        root = H.make_root({"TONA.csv": repo_csv})
        try:
            cands = self.mod.final_release_candidates(last, H.NOW)
            self.assertTrue(cands, "el reloj fijo del arnés debe dejar al menos un día candidato")
            target = cands[-1]
            self.assertEqual(target, cut)
            d = datetime.strptime(target, "%Y%m%d")
            xl = final_xlsx(d.strftime("%B"), d.day, d.strftime("%a"), 0.9790)

            def serve(url):
                if "/d_release/md/" in url:
                    if url.endswith("md%s.xlsx" % target):
                        return 200, xl
                    return 404, b"not found"
                return 200, body
            rc, calls, _ = H.run_new("fetch_tona", serve, root)
            self.assertEqual(rc, 0)
            out = H.read(root, "TONA.csv").decode()
            self.assertIn("%s,0.9790,0.9790,0.9790,0.9790,0" % target, out)
            self.assertTrue(out.rstrip().splitlines()[-1].startswith(target))
            self.assertTrue(any("/d_release/md/" in u for u in calls))
            # la misma descarga otra vez: sin cambios (NOOP), y el 404 de los demás días no es un fallo
            rc2, _, _ = H.run_new("fetch_tona", serve, root)
            self.assertEqual(rc2, 0)
            latest = json.load(open(os.path.join(root, "data", "_ingest", "latest", "actions__fetch_tona.json")))
            self.assertNotIn(latest["files"]["TONA.csv"]["status"], ("INVALID", "REGRESSION_BLOCKED"))
        finally:
            shutil.rmtree(root, ignore_errors=True)


def boj_json_lu(rows, last_update):
    d = json.loads(H.boj_json(rows))
    d["RESULTSET"][0]["LAST_UPDATE"] = int(last_update)
    return json.dumps(d).encode()


class TonaSourceAndControl(unittest.TestCase):
    """t608u (8-dic-2026): fuente de cada día (boj_api / boj_final_results) y control entre fuentes con tolerancia 0."""

    def setUp(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("fetch_tona_t608u", os.path.join(ROOT, "scripts", "fetch_tona.py"))
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)
        rows = H.repo_rows("TONA.csv")
        lo = (H.NOW.replace(year=H.NOW.year - 5)).strftime("%Y%m") + "01"
        api = [r for r in rows if r[0] >= lo]
        self.cands = self.mod.final_release_candidates("00000000", H.NOW)
        self.cut = self.cands[-1]
        self.api = [r for r in api if r[0] < self.cut]

    def root(self):
        return H.make_root({"TONA.csv": self.mod.render_csv([(d, float(v)) for d, v in self.api])})

    def serve(self, releases, last_update):
        body = boj_json_lu(self.api, last_update) if last_update else H.boj_json(self.api)

        def s(url):
            if "/d_release/md/" in url:
                for ymd, content in releases.items():
                    if url.endswith("md%s.xlsx" % ymd):
                        return 200, content
                return 404, b"not found"
            return 200, body
        return s

    def xlsx(self, ymd, avg):
        d = datetime.strptime(ymd, "%Y%m%d")
        return final_xlsx(d.strftime("%B"), d.day, d.strftime("%a"), avg)

    def sources(self, root):
        p = os.path.join(root, "data", "_ingest", "derived_provenance", "TONA_source.csv")
        with open(p, newline="") as fh:
            return {r["DATE"]: r["SOURCE"] for r in csv.DictReader(fh)}

    def test_api_without_last_update_does_not_query_final_results(self):
        root = self.root()
        try:
            rc, calls, _ = H.run_new("fetch_tona", self.serve({}, None), root)
            self.assertEqual(rc, 0)
            self.assertFalse([u for u in calls if "/d_release/md/" in u])
            src = self.sources(root)
            self.assertTrue(src and set(src.values()) == {"boj_api"})
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_source_per_day_final_results_then_api_takes_over(self):
        root = self.root()
        try:
            rc, _, _ = H.run_new("fetch_tona", self.serve({self.cut: self.xlsx(self.cut, 0.9790)}, "20991231"), root)
            self.assertEqual(rc, 0)
            self.assertIn("%s,0.9790" % self.cut, H.read(root, "TONA.csv").decode())
            src = self.sources(root)
            self.assertEqual(src[self.cut], "boj_final_results")
            self.assertEqual(src[self.api[-1][0]], "boj_api")
            # la API trae ahora el día con el mismo valor: la fuente pasa a boj_api y el control no avisa
            self.api = self.api + [(self.cut, "0.9790")]
            rc2, _, _ = H.run_new("fetch_tona", self.serve({self.cut: self.xlsx(self.cut, 0.9790)}, "20991231"), root)
            self.assertEqual(rc2, 0)
            self.assertEqual(self.sources(root)[self.cut], "boj_api")
            latest = json.load(open(os.path.join(root, "data", "_ingest", "latest", "actions__fetch_tona.json")))
            self.assertFalse([e for e in latest.get("errors", []) if e.get("kind") == "DEGRADED"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_control_tolerance_zero_alerts_on_mismatch(self):
        root = self.root()
        try:
            last = self.api[-1][0]
            rc, _, _ = H.run_new("fetch_tona", self.serve({last: self.xlsx(last, float(self.api[-1][1]) + 0.001)},
                                                          "20991231"), root)
            self.assertEqual(rc, 0)                                   # aviso, no derriba el job
            latest = json.load(open(os.path.join(root, "data", "_ingest", "latest", "actions__fetch_tona.json")))
            deg = [e for e in latest.get("errors", []) if e.get("kind") == "DEGRADED"]
            self.assertEqual(len(deg), 1)
            self.assertIn("discrepancia boj_api vs boj_final_results", deg[0]["detail"])
            self.assertIn(last, deg[0]["detail"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_control_detects_mismatch_from_previous_complement(self):
        m = self.mod
        checked, bad = m.control_sources([("20261204", 1.227), ("20261207", 1.230)], {},
                                         {"20261207": 1.227}, {"20261207": "boj_final_results"})
        self.assertEqual(checked, ["20261207"])
        self.assertEqual(bad, [("20261207", 1.230, 1.227)])
        checked, bad = m.control_sources([("20261207", 1.227)], {}, {"20261207": 1.2270}, {"20261207": "boj_final_results"})
        self.assertEqual((checked, bad), (["20261207"], []))

    def test_api_announces_newer(self):
        f = self.mod.api_announces_newer
        self.assertTrue(f("20261204", 20261208))
        self.assertFalse(f("20261204", 20261204))
        self.assertFalse(f("20261204", None))


if __name__ == "__main__":
    unittest.main()
