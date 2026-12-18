"""t656u (OWNER 13-dic-2026): VOTE_DIR=0 → el módulo se trata como ALWAYS_NA; tamaños en data/filters_size.csv.

Fixtures fijas (t634u) en tests/fixtures/t656u_filters/: correos reales de TradingView de la sesión 2026-12-11
(XCCY 2.9.0, POS 1.2.7, FFVA 1.6.1 con ROLE=FILTER y VOTE_DIR=0; FFVA 1.6.0 sin ROLE). No modifica tests existentes.
"""
import csv
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import filters_size as F  # noqa: E402
import votes_ingest as V  # noqa: E402

FIX = Path(ROOT) / "tests" / "fixtures" / "t656u_filters"
FILTER_MAILS = json.loads((FIX / "mails_20261211_filters.json").read_text(encoding="utf-8"))
ALL_MAILS = json.loads((FIX / "mails_20261211_all.json").read_text(encoding="utf-8"))
SESSION = date(2026, 12, 11)


def _numeric_sum(votes):
    return sum(int(v) for v in votes if v not in ("NA", ""))


class VoteDirZero(unittest.TestCase):
    def test_vote_dir_0_mail_does_not_move_the_count(self):
        ccys = ("USD", "EUR", "GBP", "JPY", "AUD", "NZD", "CAD", "CHF")
        states = ("ACCUM", "ACCUM", "DIST", "SC", "LIQ", "FLAT_OI", "ACCUM", "DIST")
        before = [V._vote("FFVA_G8", c, {}, s, "FRESH", False)[0] for c, s in zip(ccys, states)]
        self.assertNotEqual(_numeric_sum(before), 0)  # sin VOTE_DIR, FFVA votaría (+1/−1)
        after = [V._vote("FFVA_G8", c, {"ROLE": "FILTER", "VOTE_DIR": "0"}, s, "FRESH", False)[0]
                 for c, s in zip(ccys, states)]
        self.assertEqual(after, ["NA"] * 8)
        self.assertEqual(_numeric_sum(after), 0)

    def test_rule_is_generic_not_a_manual_ffva_exception(self):
        self.assertEqual(V._vote("POL_G8", "USD", {"VOTE_DIR": "0", "USD_CLASS_ELIGIBLE": "YES",
                                                   "USD_REPRICE_COUNTED": "FULL", "USD_NOW_DIRECTION": "HAWKISH"},
                                 "", "FRESH", False)[0], "NA")
        # sin VOTE_DIR, el resto de módulos vota igual que antes
        self.assertEqual(V._vote("POL_G8", "USD", {"USD_CLASS_ELIGIBLE": "YES", "USD_REPRICE_COUNTED": "FULL",
                                                   "USD_NOW_DIRECTION": "HAWKISH"}, "", "FRESH", False)[0], "+1")
        self.assertEqual(V._vote("IYDT_2Y", "USD", {}, "NEG_EXTREME", "FRESH", False),
                         (V.IYDT_BANDS.get("NEG_EXTREME", "NA"), False))

    def test_real_mails_rows_unchanged_for_other_modules(self):
        rows = V.rows_from_messages(ALL_MAILS, SESSION, True)
        others = [r for r in rows if r["script"] not in ("FFVA_G8", "XCCY_G8", "POS_G8")]
        self.assertTrue(others)
        for r in rows:
            if r["script"] in ("XCCY_G8", "POS_G8"):
                self.assertEqual(r["voto"], "NA")

    def test_historical_ffva_rows_are_not_rewritten(self):
        src = Path(ROOT, "data", "votes.csv")
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        path = os.path.join(tmp, "votes.csv")
        shutil.copy(src, path)
        before = Path(path).read_bytes()
        # pasada 18-dic-2026: mismo corte de fecha que hist_after (antes comparaba todo el histórico con el tramo <= 11-dic)
        hist = [r for r in csv.DictReader(io.StringIO(before.decode("utf-8")))
                if r["script"] == "FFVA_G8" and r["fecha_cierre"] <= "2026-12-11"]
        self.assertTrue(any(r["voto"] in ("+1", "-1") for r in hist))  # el histórico sí votó
        rows = V.rows_from_messages(ALL_MAILS, SESSION, True)
        V.append_rows(path, rows)
        after = Path(path).read_bytes()
        self.assertTrue(after.startswith(before))
        hist_after = [r for r in csv.DictReader(io.StringIO(after.decode("utf-8")))
                      if r["script"] == "FFVA_G8" and r["fecha_cierre"] <= "2026-12-11"]
        self.assertEqual(hist_after[:len(hist)], hist)


class FiltersSize(unittest.TestCase):
    def rows(self):
        return F.rows_from_messages(FILTER_MAILS, SESSION, V.parse_payload, V.parse_when, V.bar_wat_date)

    def test_rows_from_real_11_dec_mails(self):
        by = {(r["module"], r["ccy_or_pair"]): r for r in self.rows()}
        self.assertEqual(by[("POS_G8", "EUR")]["size_buy"], "1.0")
        self.assertEqual(by[("POS_G8", "EUR")]["size_sell"], "0.5")
        self.assertEqual(by[("FFVA_G8", "JPY")]["size_buy"], "0.5")
        self.assertEqual(by[("FFVA_G8", "JPY")]["size_sell"], "1.0")
        self.assertEqual(by[("FFVA_G8", "USD")]["script_version"], "1.6.1")  # 1.6.0 sin ROLE no entra
        self.assertEqual(by[("XCCY_G8", "ALL")]["gate_state"], "OK")
        self.assertEqual((by[("XCCY_G8", "GBP")]["gate_state"], by[("XCCY_G8", "GBP")]["blind"]), ("", "true"))
        self.assertEqual(by[("POS_G8", "PAIR:EURUSD")]["size_sell"], "0.50000000")

    def test_append_only_and_validator(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        path = os.path.join(tmp, "filters_size.csv")
        n = F.append_rows(path, self.rows())
        self.assertGreater(n, 0)
        data = Path(path).read_bytes()
        self.assertEqual(F.validate_text(data.decode()), [])
        self.assertEqual(F.append_rows(path, self.rows()), 0)
        self.assertEqual(Path(path).read_bytes(), data)

    def test_validator_rejects_bad_rows(self):
        head = ",".join(F.COLUMNS) + "\n"
        self.assertTrue(F.validate_text(head + "2026-12-11,FFVA_G8,1.6.1,EUR,x,0.5,,false,\n"))
        self.assertTrue(F.validate_text(head + "2026-12-11,XCCY_G8,2.9.0,ALL,,,MAYBE,false,\n"))
        self.assertTrue(F.validate_text(head + "2026-12-11,RISK_G8,1,G8,,,,false,\n"))
        self.assertTrue(F.validate_text("date,module\n"))

    def test_old_mail_without_role_is_not_a_filter_row(self):
        old = [m for m in FILTER_MAILS if "SCRIPT_VERSION=1.6.0" in m["body"]]
        self.assertTrue(old)
        self.assertEqual(F.rows_from_messages(old, SESSION, V.parse_payload, V.parse_when, V.bar_wat_date), [])

    def test_votes_csv_schema_untouched(self):
        self.assertNotIn("size_buy", V.COLUMNS)
        self.assertEqual(V.COLUMNS[-1], "report_date")


if __name__ == "__main__":
    unittest.main()
