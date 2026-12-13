"""t655u (OWNER 13-dic-2026): las filas PROXY de NZD_CASH_ON se recalculan cuando cambia NZD_OCR.

Fixture fija con los datos reales del 12-dic-2026 (tests/fixtures/t655u_feed_proxy/): NZD_CASH_ON con
PROXY 2,75 el 10-12 y el 11-12 y NZD_OCR ya en 3,00 desde el 10-12. No modifica tests existentes.
"""
import os
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import feed_proxy as FP  # noqa: E402
from g8common import schedule as SC  # noqa: E402

FIX = Path(ROOT) / "tests" / "fixtures" / "t655u_feed_proxy"
CASH = (FIX / "NZD_CASH_ON_20261212.csv").read_text(encoding="utf-8")
OCR = (FIX / "NZD_OCR_20261212.csv").read_text(encoding="utf-8")
AS_OF = date(2026, 12, 12)


def _real_rows(text):
    return [l for l in text.splitlines()[1:] if l and ",PROXY," not in l]


class ProxyRecalc(unittest.TestCase):
    def setUp(self):
        self.cals = SC.load_calendars(ROOT)
        self.sub = [s for s in FP.load_substitutes(ROOT) if s.feed_id == "NZD_CASH_ON"][0]

    def test_fixture_is_the_real_12_dec_state(self):
        self.assertIn("2026-12-10,2.75,PROXY,NZD_OCR,2026-12-04", CASH)
        self.assertIn("2026-12-11,2.75,PROXY,NZD_OCR,2026-12-04", CASH)
        self.assertIn("20261210,3.0000", OCR)

    def test_proxy_rows_follow_new_ocr_with_new_origin_date(self):
        new_b, ev, st = FP.apply_one(ROOT, self.sub, self.cals, AS_OF, file_text=CASH, sub_text=OCR)
        self.assertIsNotNone(new_b)
        text = new_b.decode()
        self.assertIn("2026-12-10,3,PROXY,NZD_OCR,2026-12-10\n", text)
        self.assertIn("2026-12-11,3,PROXY,NZD_OCR,2026-12-11\n", text)
        self.assertNotIn(",2.75,PROXY,NZD_OCR,2026-12-04", text)
        self.assertTrue(any(e.kind == "proxy_recalc" for e in ev))
        self.assertEqual(st.last_official, "2026-12-09")  # una PROXY nunca cuenta como dato real

    def test_real_b2_rows_are_never_rewritten(self):
        new_b, _, _ = FP.apply_one(ROOT, self.sub, self.cals, AS_OF, file_text=CASH, sub_text=OCR)
        out = new_b.decode()
        for line in _real_rows(CASH):
            d, v = line.split(",")[:2]
            self.assertIn("%s,%s,,," % (d, v), out)
        # aunque la OCR cambie en una fecha con dato real, ese dato real sigue igual
        self.assertIn("2026-12-09,2.84,,,", out)

    def test_proxy_disappears_when_real_data_arrives(self):
        official = "Date,Value\n" + "\n".join(",".join(l.split(",")[:2]) for l in _real_rows(CASH)) + "\n2026-12-10,3.05\n"
        new_b, ev, _ = FP.apply_one(ROOT, self.sub, self.cals, AS_OF, file_text=CASH, sub_text=OCR,
                                    official_text=official)
        text = new_b.decode()
        self.assertIn("2026-12-10,3.05,,,", text)
        self.assertNotIn("2026-12-10,3,PROXY", text)
        self.assertNotIn("2026-12-10,2.75,PROXY", text)
        self.assertIn("2026-12-11,3,PROXY,NZD_OCR,2026-12-11", text)
        self.assertTrue(any(e.kind == "recovered" for e in ev))

    def test_no_rewrite_when_substitute_unchanged(self):
        new_b, _, _ = FP.apply_one(ROOT, self.sub, self.cals, AS_OF, file_text=CASH, sub_text=OCR)
        again, ev, _ = FP.apply_one(ROOT, self.sub, self.cals, AS_OF, file_text=new_b.decode(), sub_text=OCR)
        self.assertIsNone(again)
        self.assertFalse(any(e.kind == "proxy_recalc" for e in ev))


if __name__ == "__main__":
    unittest.main()
