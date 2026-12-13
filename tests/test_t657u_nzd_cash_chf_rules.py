"""t657u (OWNER 13-dic-2026): reglas NZD_CASH_ON (diaria, desfase 1 día hábil NZ + 1 de gracia, 20:15 WAT; las filas PROXY
nunca cuentan como frescas) y CHF_CURVE_METH_BREAK.json (metadatos: fuera de frescura, con control de esquema).
Lógica con fixtures fijas en memoria (t634u); sin datos vivos."""
import csv
import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import health_monitor as HM  # noqa: E402
from g8common import freshness as FR  # noqa: E402

RULES, PARAMS, OUTPUTS, CALS = FR.load_config(ROOT)
OUT = {o["file"]: o for o in OUTPUTS}


def U(s):
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)


class NzdCashRule(unittest.TestCase):
    def test_rule_is_daily_with_2bd_offset_at_2015_wat(self):
        r, p = RULES["NZ_CASH"], PARAMS["NZ_CASH"]
        self.assertEqual((r["timezone"], r["pub_local"], r["pub_offset_bd"], r["frequency"]), ("Africa/Malabo", "20:15", "2", "daily"))
        self.assertEqual((p["model"], p["g_min"], p["g_status"]), ("bd_offset", "0", "APROBADO"))
        self.assertEqual(OUT["NZD_CASH_ON.csv"]["timezone"], "Africa/Malabo")

    def test_real_old_observation_is_late_never_unknown(self):
        o = OUT["NZD_CASH_ON.csv"]
        # lunes 14-dic 21:00 WAT (20:00Z), pasadas las 20:15 WAT: el dato real vigente debe ser el del 10-dic
        ev = FR.evaluate(o, RULES["NZ_CASH"], PARAMS["NZ_CASH"], CALS, U("2026-12-14T20:00:00"), {date(2026, 12, 9)})
        self.assertEqual(ev["expected_obs"], "2026-12-10")
        self.assertIn(ev["state"], FR.LATE_STATES)
        self.assertNotIn(ev["state"], ("UNKNOWN_SCHEDULE", "UNKNOWN"))
        ok = FR.evaluate(o, RULES["NZ_CASH"], PARAMS["NZ_CASH"], CALS, U("2026-12-14T20:00:00"), {date(2026, 12, 11)})
        self.assertNotIn(ok["state"], FR.LATE_STATES)

    def test_proxy_rows_do_not_count_as_observations(self):
        data = b"Date,Value,Status,Source,ProxyDate\n2026-12-09,2.75,,B2,\n2026-12-10,3.0,PROXY,,2026-12-10\n2026-12-11,3.0,PROXY,,2026-12-11\n"
        self.assertEqual(FR.valued_obs_dates_from_bytes(data), {date(2026, 12, 9)})
        self.assertTrue({date(2026, 12, 10), date(2026, 12, 11)}.isdisjoint(FR.complete_obs_dates_from_bytes(data)))
        # con el 10 y el 11 solo PROXY, a las 21:00 WAT del lunes 14 el feed está atrasado
        o = OUT["NZD_CASH_ON.csv"]
        ev = FR.evaluate(o, RULES["NZ_CASH"], PARAMS["NZ_CASH"], CALS, U("2026-12-14T20:00:00"), FR.valued_obs_dates_from_bytes(data))
        self.assertIn(ev["state"], FR.LATE_STATES)

    def test_unknown_with_b2_anchor_still_uses_source_table_clock(self):
        item = {"file": "NZD_CASH_ON.csv", "status": "UNKNOWN", "state": "UNKNOWN_SCHEDULE", "verified_download_utc": "2026-11-23T20:02:55Z"}
        self.assertTrue(HM.uses_source_table_clock(RULES["NZ_CASH"], PARAMS, item))
        self.assertEqual(HM.source_clock_rule(RULES["NZ_CASH"], list(RULES.values()), PARAMS, force=True)["rule_id"], "NZ_B2")
        self.assertFalse(HM.uses_source_table_clock(RULES["NZ_CASH"], PARAMS, {"status": "UNKNOWN", "state": "UNKNOWN_SCHEDULE"}))
        # el motor de frescura puede dar otro estado (p. ej. NO_PUBLICATION) y health_derivatives.cash() dejar status UNKNOWN con el ancla
        self.assertTrue(HM.uses_source_table_clock(RULES["NZ_CASH"], PARAMS, dict(item, state="NO_PUBLICATION")))


class ChfMethBreak(unittest.TestCase):
    def _root(self, brk, marked, spot_last):
        tmp = tempfile.mkdtemp()
        d = Path(tmp) / "data"
        d.mkdir()
        (d / "CHF_METH_BREAK.tmp").write_text("")
        (d / "CHF_CURVE_METH_BREAK.json").write_text(json.dumps({"marked": marked, "last_snb1a_daily_date": brk}), encoding="utf-8")
        (d / "CHF_SPOT_10Y_DAILY.csv").write_text("date,v\n2026-12-09,1.0\n%s,1.0\n" % spot_last, encoding="utf-8")
        return tmp

    def test_valid_metadata_is_current_not_a_freshness_row(self):
        it = HM.chf_meth_break_item(self._root("2026-12-10", True, "2026-12-10"))
        self.assertEqual((it["status"], it["state"]), ("CURRENT", "METADATA"))
        self.assertEqual(RULES["CHF_METH_BREAK"]["frequency"], "excluded")  # sin reloj de frescura
        self.assertNotIn("CHF_CURVE_METH_BREAK.json", RULES["CHF_SPOT_SNB1A"]["files"])

    def test_invalid_metadata_is_an_error(self):
        self.assertEqual(HM.chf_meth_break_item(self._root("2026-12-10", False, "2026-12-10"))["status"], "ERROR")
        bad = HM.chf_meth_break_item(self._root("2026-12-11", True, "2026-12-10"))
        self.assertEqual((bad["status"], bad["state"]), ("ERROR", "SCHEMA_INVALID"))


if __name__ == "__main__":
    unittest.main()
