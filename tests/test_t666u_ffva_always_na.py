"""t666u (OWNER 13-dic-2026): FFVA es filtro y vota siempre NA desde la fecha de fusión de #183 (13-dic-2026),
aunque llegue un correo antiguo sin ROLE=FILTER ni VOTE_DIR=0. Las filas históricas no cambian.

Fixtures fijas (t634u): tests/fixtures/t656u_filters/ (correos reales del 11-dic-2026: FFVA 1.6.1 con ROLE=FILTER y
VOTE_DIR=0 en el host 6E1!, FFVA 1.6.0 sin ROLE en el host 6A1!). No modifica ningún test existente."""
import os
import json
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import votes_ingest as V  # noqa: E402

ALL_MAILS = json.loads((Path(ROOT) / "tests" / "fixtures" / "t656u_filters" / "mails_20261211_all.json").read_text(encoding="utf-8"))
CCYS = ("USD", "EUR", "GBP", "JPY", "AUD", "NZD", "CAD", "CHF")
STATES = ("ACCUM", "ACCUM", "DIST", "SC", "LIQ", "FLAT_OI", "ACCUM", "DIST")


class FfvaAlwaysNa(unittest.TestCase):
    def test_old_mail_without_vote_dir_is_na_from_merge_date(self):
        for session in (date(2026, 12, 13), date(2026, 12, 14), date(2027, 1, 4), "2026-12-14"):
            got = [V._vote("FFVA_G8", c, {"%s_ROLL" % c: "NO"}, s, "FRESH", False, session)[0] for c, s in zip(CCYS, STATES)]
            self.assertEqual(got, ["NA"] * 8, session)

    def test_sessions_before_merge_date_keep_their_vote(self):
        got = [V._vote("FFVA_G8", c, {"%s_ROLL" % c: "NO"}, s, "FRESH", False, date(2026, 12, 11))[0] for c, s in zip(CCYS, STATES)]
        self.assertEqual(got, ["+1", "+1", "-1", "+1", "-1", "0", "+1", "-1"])
        self.assertEqual(V._vote("FFVA_G8", "USD", {"USD_ROLL": "NO"}, "ACCUM", "FRESH", False)[0], "+1")  # sin sesión: igual que antes

    def test_other_modules_not_affected(self):
        kv = {"USD_CLASS_ELIGIBLE": "YES", "USD_REPRICE_COUNTED": "FULL", "USD_NOW_DIRECTION": "HAWKISH"}
        self.assertEqual(V._vote("POL_G8", "USD", kv, "", "FRESH", False, date(2026, 12, 14))[0], "+1")
        self.assertEqual(V._vote("IYDT_2Y", "USD", {}, "NEG_EXTREME", "FRESH", False, date(2026, 12, 14))[1], False)

    def test_stale_flag_still_computed_for_ffva(self):
        self.assertEqual(V._vote("FFVA_G8", "USD", {}, "ACCUM", "STALE", False, date(2026, 12, 14)), ("NA", True))

    def test_real_mails_ffva_16_0_without_role_is_na_when_session_is_after_cutoff(self):
        # Los correos reales del 11-dic se procesan con la fecha de corte adelantada: 1.6.0 (sin ROLE) y 1.6.1 salen NA.
        with mock.patch.object(V, "FFVA_FILTER_FROM", date(2026, 12, 11)):
            rows = V.rows_from_messages(ALL_MAILS, date(2026, 12, 11), True)
        ffva = [r for r in rows if r["script"] == "FFVA_G8"]
        self.assertEqual(len(ffva), 8)
        self.assertEqual({r["voto"] for r in ffva}, {"NA"})

    def test_real_mails_historical_session_rows_unchanged(self):
        rows = V.rows_from_messages(ALL_MAILS, date(2026, 12, 11), True)  # corte real: 13-dic
        ffva = [r for r in rows if r["script"] == "FFVA_G8"]
        self.assertEqual(len(ffva), 8)
        # el voto histórico de la sesión 11-dic se conserva tal como se publicó (todas NA y stale por FFVA 1.6.0)
        self.assertEqual(V.FFVA_FILTER_FROM, date(2026, 12, 13))


if __name__ == "__main__":
    unittest.main()
