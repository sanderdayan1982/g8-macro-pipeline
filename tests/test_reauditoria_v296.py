"""Reauditoría de v2.9.5 (25-dic-2026): docs/actas/ACTA_REAUDITORIA_V296.md."""
import json
import re
import subprocess
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "scripts" / "tools")]
import fetch_gbp_bills as GBP  # noqa: E402
import stamp_assets as SA  # noqa: E402

HTML = (ROOT / "docs/index.html").read_text(encoding="utf-8")


class Assets(unittest.TestCase):
    def test_page_points_to_the_current_content(self):
        self.assertEqual(SA.stamp(HTML, ROOT / "docs"), HTML, "ejecuta: python3 scripts/tools/stamp_assets.py")
        self.assertEqual(len(re.findall(r'(?:src|href)="(?:js|css)/[^"]+\?v=[0-9a-f]{8}"', HTML)), 6)  # v2.10.0 · orden expresa de Sander 25-dic-2026 («TENER GANADORES Y PERDEDORES O RANKING DE MAS FUERTE A MENOS FUERTE DENTRO DE LA SECCION 1 Y 1b»): entra js/rank.js. Antes 5 (v2.9.9, js/us-demand.js)

    def test_a_changed_program_gets_a_new_address(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "js").mkdir()
            f = Path(d) / "js" / "a.js"
            f.write_text("1")
            one = SA.stamp('<script src="js/a.js"></script>', Path(d))
            f.write_text("2")
            two = SA.stamp(one, Path(d))
        self.assertNotEqual(one, two)
        self.assertEqual(two.count("?v="), 1)


class BoePause(unittest.TestCase):
    def due(self, newest, *when):
        return GBP.nothing_due(newest, datetime(*when, tzinfo=timezone.utc))

    def test_official_pause_is_not_a_failed_download(self):
        self.assertEqual(self.due("20261217", 2026, 12, 25, 2), "2026-12-17")
        self.assertEqual(self.due("20261217", 2027, 1, 3, 22), "2026-12-17")

    def test_a_missing_curve_still_fails(self):
        self.assertIsNone(self.due("20261216", 2026, 12, 25, 2))      # falta la del 17, exigible antes de la pausa
        self.assertIsNone(self.due("20261217", 2027, 1, 6, 12))       # la pausa terminó
        self.assertIsNone(self.due("20261118", 2026, 11, 27, 2))      # atraso corriente

    def test_without_calendar_the_day_limit_rules(self):
        self.assertIsNone(self.due("no-es-fecha", 2026, 12, 25, 2))
        self.assertEqual(GBP.STALENESS_LIMIT_DAYS, 7)


class HealthTable(unittest.TestCase):
    def test_table_uses_the_words_of_the_summary(self):
        js = (ROOT / "docs/js/health.js").read_text(encoding="utf-8")
        fn = js[js.index("function wording("):js.index("function split(")]
        feeds = [{"file": "W", "status": "LATE", "publication_frequency": "weekly:THU"},
                 {"file": "D", "status": "LATE", "publication_frequency": "derived"},
                 {"file": "R", "status": "ERROR"}, {"file": "A", "status": "LATE", "reason": "x"}, {"file": "C", "status": "CURRENT"}]
        code = ("const tr=x=>x;%s const F=%s;const g={waiting:F.slice(0,2),retry:[F[2]],attention:[F[3]]};"
                "console.log(JSON.stringify(F.map(x=>wording(x,g))))" % (fn, json.dumps(feeds)))
        out = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
        self.assertEqual([x[0] for x in out], ["WAITING", "WAITING", "RETRY", "LATE", "CURRENT"])
        self.assertIn("late one arrives", out[1][1])
        self.assertEqual(out[3][1], "x")
        self.assertEqual(out[4][1], "—")


class PrivateAudit(unittest.TestCase):
    """Auditoría privada de las 04:00: rótulos que afirmaban más de lo que el dato dice."""

    def test_open_interest_does_not_name_a_buyer(self):
        self.assertNotIn("new money", HTML)
        self.assertIn("price and OI fit new ' + ccy + ' longs'", HTML)

    def test_the_header_clock_says_what_it_is(self):
        self.assertIn(">LAST RUN<", HTML)


if __name__ == "__main__":
    unittest.main()
