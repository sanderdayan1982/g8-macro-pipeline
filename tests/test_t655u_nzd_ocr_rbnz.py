"""t655u (OWNER 13-dic-2026): NZD_OCR_RBNZ (B2 INM.DP1.N) con prioridad RBNZ > BIS > policy_decisions.

Fixtures fijas (t634u) en tests/fixtures/t655u_nzd_ocr_rbnz/:
  NZD_OCR_RBNZ_20261204.csv  columna INM.DP1.N del libro B2 publicado el 4-dic-2026 (2018-01-03..2026-12-03)
  NZD_OCR_BIS_20261212.csv   data/NZD_OCR.csv de main del 12-dic-2026 hasta el 09-12 (BIS WS_CBPOL)
No modifica tests existentes.
"""
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "mac"))

from g8common import cb_direct as CBD  # noqa: E402
from g8common import schedule as SC  # noqa: E402

FIX = Path(ROOT) / "tests" / "fixtures" / "t655u_nzd_ocr_rbnz"
RBNZ_TEXT = (FIX / "NZD_OCR_RBNZ_20261204.csv").read_text(encoding="utf-8")


def _bis_rows():
    out = []
    for line in (FIX / "NZD_OCR_BIS_20261212.csv").read_text(encoding="utf-8").splitlines()[1:]:
        f = line.split(",")
        out.append((f[0], float(f[4])))
    return out


class RbnzOcr(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cals = SC.load_calendars(ROOT)
        cls.rb = CBD.parse_rbnz_ocr(RBNZ_TEXT)
        cls.bis = _bis_rows()

    def test_comparison_1233_common_dates_0_differences(self):
        bis = {k: v for k, v in self.bis if k <= "20261203"}
        rb = dict(self.rb)
        common = sorted(set(bis) & set(rb))
        self.assertEqual(len(common), 1233)
        self.assertEqual((common[0], common[-1]), ("20211213", "20261203"))
        self.assertEqual([k for k in common if abs(bis[k] - rb[k]) > 1e-9], [])

    def test_series_map_and_publisher_carry_the_new_file(self):
        import fetch_nzd_b2 as B2
        self.assertEqual(B2.OPTIONAL_BY_ID.get("INM.DP1.N"), "NZD_OCR_RBNZ.csv")
        import push_nzd_to_github as PUB
        fam = [f for f in PUB.FAMILIES if f[0] == "NZ-B2"][0]
        self.assertIn("NZD_OCR_RBNZ.csv", fam[1])
        self.assertNotIn("NZD_OCR_RBNZ.csv", fam[2])  # opcional: su ausencia no bloquea la familia
        self.assertNotIn("NZD_OCR.csv", fam[1])        # NZD_OCR sigue siendo de Actions

    def test_columns_check(self):
        with self.assertRaises(CBD.DirectError):
            CBD.parse_rbnz_ocr("Fecha,OCR\n2026-12-03,2.75\n")
        with self.assertRaises(CBD.DirectError):
            CBD.parse_rbnz_ocr("Date,Value\n")

    def test_calendar_freshness(self):
        _, st, w = CBD.read_rbnz_ocr(RBNZ_TEXT, date(2026, 12, 7), self.cals, bis_rows=self.bis[:-4])
        self.assertEqual((st, w), ("fresh", []))
        _, st, w = CBD.read_rbnz_ocr(RBNZ_TEXT, date(2026, 12, 12), self.cals, bis_rows=None)
        self.assertEqual(st, "stale")
        self.assertIn("va tarde", w[0])

    def test_source_regression_and_holes_are_rejected(self):
        # BIS ya tiene hasta el 09-12 y el RBNZ termina el 03-12 → regresión de fuente, no se usa
        with self.assertRaises(CBD.DirectError):
            CBD.read_rbnz_ocr(RBNZ_TEXT, date(2026, 12, 12), self.cals, bis_rows=self.bis)
        holed = "\n".join(l for l in RBNZ_TEXT.splitlines() if not l.startswith("2026-11-2")) + "\n"
        with self.assertRaises(CBD.DirectError):
            CBD.read_rbnz_ocr(holed, date(2026, 12, 7), self.cals, bis_rows=[r for r in self.bis if r[0] <= "20261203"])

    def test_priority_rbnz_then_bis_then_decisions(self):
        from g8common import policy_decisions as PD
        bis = [("20261202", 2.75), ("20261203", 2.50)]          # BIS distinto el 03-12: manda el RBNZ
        rb = [("20261203", 2.75), ("20261204", 2.75)]
        rows, ahead, fixed, warns = CBD.merge(bis, rb, "NZ")
        self.assertEqual(rows, [("20261202", 2.75), ("20261203", 2.75), ("20261204", 2.75)])
        self.assertEqual((ahead, fixed), (1, 1))
        dec = [{"country": "NZ", "effective": date(2026, 12, 10), "rate": 3.0, "source": "x"}]
        out, added, _ = PD.apply(rows, "NZ", dec, date(2026, 12, 11))
        self.assertEqual(out[:3], rows)                          # policy_decisions solo prolonga por delante
        self.assertEqual(out[-2:], [("20261210", 3.0), ("20261211", 3.0)])

    def test_unreflected_decision_after_one_nz_business_day(self):
        dec = [{"country": "NZ", "effective": date(2026, 12, 10), "rate": 3.0, "source": "x"}]
        official = [r for r in self.bis if r[0] <= "20261209"]
        self.assertEqual(CBD.unreflected_decisions(official, dec, "NZ", date(2026, 12, 11), self.cals), [])
        late = CBD.unreflected_decisions(official, dec, "NZ", date(2026, 12, 14), self.cals)
        self.assertEqual(late, [("20261210", 3.0, "20261211")])
        ok = official + [("20261210", 3.0)]
        self.assertEqual(CBD.unreflected_decisions(ok, dec, "NZ", date(2026, 12, 14), self.cals), [])

    def test_alert_is_dry_in_tests_and_writes_no_state(self):
        import fetch_bis_ocr as F
        os.environ["G8_NO_SEND"] = "1"
        dec = [{"country": "NZ", "effective": date(2026, 12, 10), "rate": 3.0, "source": "x"}]
        with tempfile.TemporaryDirectory() as td:
            texts = F.alert_unreflected(td, [("20261209", 2.75)], dec, date(2026, 12, 14), self.cals)
            self.assertEqual(len(texts), 1)
            self.assertIn("no la refleja", texts[0])
            self.assertFalse(os.path.exists(os.path.join(td, "data", "_ingest", "nzd_ocr_reflect_alert_state.json")))

    def test_merge_rbnz_absent_file_keeps_bis(self):
        import fetch_bis_ocr as F
        with tempfile.TemporaryDirectory() as td:
            rows, st = F.merge_rbnz(td, [("20261203", 2.75)], date(2026, 12, 7), self.cals)
            self.assertEqual((rows, st), ([("20261203", 2.75)], "absent"))
            os.makedirs(os.path.join(td, "data"))
            Path(td, "data", "NZD_OCR_RBNZ.csv").write_text(RBNZ_TEXT, encoding="utf-8")
            rows, st = F.merge_rbnz(td, [r for r in self.bis if r[0] <= "20261203"], date(2026, 12, 7), self.cals)
            self.assertEqual(st, "fresh")
            self.assertEqual(rows[-1], ("20261203", 2.75))


if __name__ == "__main__":
    unittest.main()
