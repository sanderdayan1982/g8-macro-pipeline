"""t667u (OWNER 13-dic-2026): GBP_BILL_6M y ACM_G8_GBP no son un atraso mientras la BoE publique su curva sin el punto 0.5Y.

Fuente oficial: https://www.bankofengland.co.uk/statistics/yield-curves (FAQ «Why are the yields not available for all
maturities on some trading days?» y aviso «Festive period arrangements»). Pruebas de LÓGICA con fixtures fijos en
tests/fixtures/t667u_boe_gap/ (t634u): nunca datos vivos. Un hueco con valor publicado que no tenemos sigue siendo LATE.
"""
import io
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import openpyxl  # noqa: E402

import fetch_gbp_bills as FG  # noqa: E402
import health_derivatives as HD  # noqa: E402
import health_evidence as HE  # noqa: E402
from g8common import freshness as FR  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "t667u_boe_gap" / "data"
NOW = datetime(2026, 12, 13, 9, 0, tzinfo=timezone.utc)


def read_json(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        shutil.copytree(FIX, self.root / "data")
        (self.root / "sources").mkdir()
        shutil.copyfile(ROOT / "sources" / "calendars.csv", self.root / "sources" / "calendars.csv")
        self.ev = self.root / HD.BOE_GAP_EVIDENCE

    def evidence(self, **changes):
        doc = json.loads(self.ev.read_text())
        doc.update(changes)
        self.ev.write_text(json.dumps(doc))

    def item6(self, **kw):
        it = {"file": "GBP_BILL_6M.csv", "state": "STALE", "status": "LATE", "have_max": "2026-12-04",
              "expected_obs": "2026-12-10", "flags": ["CAUSA_CONSULTADA_SIN_NOVEDAD", "RULE_PROVISIONAL"]}
        it.update(kw)
        return it

    def itemacm(self, **kw):
        it = {"file": "ACM_G8_GBP.csv", "state": "STALE", "status": "LATE", "have_max": "2026-12-04",
              "expected_obs": "2026-12-04", "flags": ["INPUT_VERSION_UNKNOWN"]}
        it.update(kw)
        return it

    def run_refine(self, item, now=NOW):
        HE.refine(self.root, now, item, {})
        return item


class SixMonthGap(Base):
    def test_gap_published_by_boe_is_not_late(self):
        it = self.run_refine(self.item6())
        self.assertEqual((it["status"], it["state"]), ("SOURCE_GAP", "SOURCE_RANGE_GAP"))  # t676u (OWNER 13-dic-2026): hueco de fuente BoE = incidencia visible, no CURRENT
        self.assertIn("BOE_0_5Y_NOT_PUBLISHED", it["flags"])
        self.assertEqual(it["have_max"], "2026-12-04")           # el último dato oficial no se toca
        self.assertEqual(it["last_official_obs"], "2026-12-04")
        self.assertEqual(it["gap_since"], "2026-12-07")
        self.assertEqual(it["evidence_source"], "https://www.bankofengland.co.uk/statistics/yield-curves")
        self.assertIn("NO es dato nuevo", it["reason"])
        self.assertTrue((self.root / "data" / "GBP_BILL_6M.csv").read_text().rstrip().endswith("20261204,4.3195,4.3195,4.3195,4.3195,0"))

    def test_row_with_value_that_we_lack_stays_late(self):
        # la BoE publicó 9-dic CON el punto 0.5Y y no lo tenemos: es un fallo de ingesta, no un hueco de la fuente
        self.evidence(blank_dates=["2026-12-07", "2026-12-08", "2026-12-10"])
        it = self.run_refine(self.item6())
        self.assertEqual((it["status"], it["state"]), ("LATE", "STALE"))

    def test_old_or_future_evidence_does_not_excuse(self):
        self.evidence(verified_utc="2026-12-01T08:00:00Z")
        self.assertEqual(self.run_refine(self.item6())["status"], "LATE")
        self.evidence(verified_utc="2026-12-14T08:00:00Z")
        self.assertEqual(self.run_refine(self.item6())["status"], "LATE")

    def test_missing_or_wrong_evidence_does_not_excuse(self):
        self.ev.unlink()
        self.assertEqual(self.run_refine(self.item6())["status"], "LATE")
        self.ev.parent.mkdir(parents=True, exist_ok=True)
        self.ev.write_text(json.dumps({"schema": "OTHER"}))
        self.assertEqual(self.run_refine(self.item6())["status"], "LATE")

    def test_boe_not_published_up_to_expected_stays_late(self):
        self.evidence(sheet_last_date="2026-12-09", blank_dates=["2026-12-07", "2026-12-08", "2026-12-09"])
        self.assertEqual(self.run_refine(self.item6())["status"], "LATE")        # expected 10-dic: la BoE aún no la publicó

    def test_error_is_never_relabelled(self):
        it = self.run_refine(self.item6(status="ERROR", flags=["LAST_FETCH_FAILED"]))
        self.assertEqual(it["status"], "ERROR")


class AcmInheritsTheGap(Base):
    def test_acm_with_ffill_tail_inherits(self):
        it = self.run_refine(self.itemacm())
        self.assertEqual((it["status"], it["state"]), ("SOURCE_GAP", "INPUT_SOURCE_GAP"))  # t676u (OWNER 13-dic-2026): hueco de fuente BoE = incidencia visible, no CURRENT
        self.assertEqual(it["have_max"], "2026-12-04")
        self.assertIn("FFILL", it["reason"])

    def test_acm_that_stops_at_the_last_complete_day_inherits(self):
        # 24-dic-2026: acm_g8 ya no arrastra filas; el CSV termina en el último día con las 5 entradas
        p = self.root / "data" / "ACM_G8_GBP.csv"
        lines = p.read_text().splitlines()
        p.write_text("\n".join(l for l in lines if not l[:8].isdigit() or l[:8] <= "20261204") + "\n")
        it = self.run_refine(self.itemacm())
        self.assertEqual((it["status"], it["state"], it["gap_since"]), ("SOURCE_GAP", "INPUT_SOURCE_GAP", "2026-12-07"))
        self.assertIn("no añade filas", it["reason"])
        p.write_text("\n".join(l for l in lines if not l[:8].isdigit() or l[:8] <= "20261203") + "\n")
        self.assertEqual(self.run_refine(self.itemacm())["status"], "LATE")      # le falta un día que sí podía calcular

    def test_acm_without_ffill_mark_stays_late(self):
        p = self.root / "data" / "ACM_G8_GBP.csv"
        p.write_text(p.read_text().replace("_FFILL", ""))
        self.assertEqual(self.run_refine(self.itemacm())["status"], "LATE")

    def test_acm_behind_its_other_inputs_stays_late(self):
        p = self.root / "data" / "ACM_G8_GBP.csv"
        lines = p.read_text().splitlines()
        p.write_text("\n".join(l for l in lines if not l.startswith(("20261209", "20261210"))) + "\n")
        self.assertEqual(self.run_refine(self.itemacm())["status"], "LATE")

    def test_acm_not_excused_when_its_own_last_row_is_older_than_the_gap_input(self):
        self.assertEqual(self.run_refine(self.itemacm(have_max="2026-12-03"))["status"], "LATE")


def make_sheet(rows):
    """Libro mínimo con el diseño de la BoE: hoja '4. spot curve', fila 'years:' y una fila por fecha."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "4. spot curve"
    ws.append(["UK nominal spot curve"])
    ws.append([])
    ws.append(["Maturity"])
    ws.append(["years:", 0.5, 1, 1.5, 2, 5, 10])
    ws.append(["#VALUE!"])
    for d, vals in rows:
        ws.append([d] + vals)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


class FetcherEvidence(unittest.TestCase):
    D0, D1 = datetime(2026, 1, 1), datetime(2026, 12, 31)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ctx = types.SimpleNamespace(root=tmp.name)
        FG._SHEET_FACTS.clear()
        self.addCleanup(FG._SHEET_FACTS.clear)

    def sheet(self, blank_days):
        rows = []
        for n, d in enumerate(["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07", "2026-12-08"]):
            six = "" if d in blank_days else 4.3 + n / 100
            rows.append((datetime.fromisoformat(d), [six, 4.4, None, 4.6, 4.8, 5.1]))
        rows.append((datetime(2026, 12, 9), [None, None, None, None, None, None]))      # fila sin curva: no es publicación
        return make_sheet(rows)

    def test_blank_rows_are_only_published_rows_without_the_tenor(self):
        pub, blank = FG._sheet_blank_rows(self.sheet({"2026-12-07", "2026-12-08"}), 0.5, self.D0, self.D1)
        self.assertEqual(pub[-1], "2026-12-08")
        self.assertNotIn("2026-12-09", pub)
        self.assertEqual(blank, ["2026-12-07", "2026-12-08"])

    def test_evidence_file_is_written_and_unions_across_runs(self):
        FG._SHEET_FACTS.update(published=["2026-12-07", "2026-12-08"], blank=["2026-12-07", "2026-12-08"])
        doc = FG.write_source_gap(self.ctx, {"GBP_BILL_6M.csv": [("20261204", 4.3195)]})
        self.assertEqual(doc["blank_dates"], ["2026-12-07", "2026-12-08"])
        self.assertEqual(doc["doc_url"], "https://www.bankofengland.co.uk/statistics/yield-curves")
        # el mes siguiente la hoja «latest» solo trae enero: las fechas vacías de diciembre se conservan
        FG._SHEET_FACTS.clear()
        FG._SHEET_FACTS.update(published=["2027-01-04"], blank=["2027-01-04"])
        doc = FG.write_source_gap(self.ctx, {"GBP_BILL_6M.csv": [("20261204", 4.3195)]})
        self.assertEqual(doc["blank_dates"], ["2026-12-07", "2026-12-08", "2027-01-04"])

    def test_a_date_that_gets_a_value_leaves_the_gap(self):
        FG._SHEET_FACTS.update(published=["2026-12-07", "2026-12-08"], blank=["2026-12-07", "2026-12-08"])
        FG.write_source_gap(self.ctx, {"GBP_BILL_6M.csv": []})
        FG._SHEET_FACTS.clear()
        FG._SHEET_FACTS.update(published=["2026-12-07", "2026-12-08"], blank=["2026-12-08"])
        doc = FG.write_source_gap(self.ctx, {"GBP_BILL_6M.csv": [("20261207", 4.31)]})
        self.assertEqual(doc["blank_dates"], ["2026-12-08"])

    def test_no_sheet_no_evidence(self):
        self.assertIsNone(FG.write_source_gap(self.ctx, {"GBP_BILL_6M.csv": []}))


class FestivePause(unittest.TestCase):
    """«Festive period arrangements»: última publicación el viernes 18-dic-2026; reanuda el lunes 4-ene-2027 con las
    curvas de los días intermedios. https://www.bankofengland.co.uk/statistics/yield-curves"""

    @classmethod
    def setUpClass(cls):
        cls.rules, cls.params, cls.outputs, cls.cals = FR.load_config(str(ROOT))
        cls.out = {o["file"]: o for o in cls.outputs}

    def state(self, name, have_max, now):
        o = self.out[name]
        rule, param = self.rules[o["rule_id"]], self.params[o["rule_id"]]
        d, have = date(2026, 12, 1), set()
        while d <= have_max:
            if d.weekday() < 5:
                have.add(d)
            d += timedelta(days=1)
        return FR.evaluate(o, rule, param, self.cals, now, have)

    def test_every_boe_curve_output_uses_the_pause_calendar(self):
        for f in ("GBP_BILL_1Y.csv", "GBP_BILL_2Y.csv", "GBP_BILL_5Y.csv", "GBP_BILL_10Y.csv", "GBP_BILL_6M.csv", "RY_G8_GBP.csv"):
            self.assertEqual(self.out[f]["calendar"], "GB|BOE_CURVE_PAUSE", f)

    def test_during_the_pause_the_last_published_curve_is_current(self):
        for when in (datetime(2026, 12, 22, 12, tzinfo=timezone.utc), datetime(2026, 12, 31, 12, tzinfo=timezone.utc),
                     datetime(2027, 1, 3, 12, tzinfo=timezone.utc)):
            r = self.state("GBP_BILL_1Y.csv", date(2026, 12, 17), when)
            self.assertIn(r["state"], ("CURRENT", "NO_PUBLICATION"), (when, r["state"]))
            self.assertEqual(r["expected_obs"], "2026-12-17")

    def test_outputs_calendar_overrides_the_rule_calendar(self):
        # freshness.evaluate: cal = output.calendar or rule.calendar. La regla (hash fijado por t334u) conserva "GB";
        # el calendario con la pausa solo vive en freshness_outputs.csv y es el que se aplica de verdad.
        o = self.out["GBP_BILL_1Y.csv"]
        self.assertEqual(self.rules[o["rule_id"]]["calendar"], "GB")
        r = self.state("GBP_BILL_1Y.csv", date(2026, 12, 17), datetime(2026, 12, 24, 12, tzinfo=timezone.utc))
        self.assertEqual(r["calendar"], "GB|BOE_CURVE_PAUSE")
        self.assertEqual(r["expected_obs"], "2026-12-17")

    def test_before_the_pause_is_unchanged(self):
        # lunes 14-dic 12:00Z: la curva del 11-dic se publica el lunes 14 (sin hora: exigible al acabar ese día),
        # por eso lo exigible es el 10-dic y la del 11-dic está PENDING_TIME_UNKNOWN (no es atraso todavía).
        r = self.state("GBP_BILL_1Y.csv", date(2026, 12, 10), datetime(2026, 12, 14, 12, tzinfo=timezone.utc))
        self.assertEqual(r["expected_obs"], "2026-12-10")
        self.assertEqual(r["state"], "PENDING_TIME_UNKNOWN")
        # martes 15-dic: ya es exigible el 11-dic; sin dato nuevo sigue siendo atraso
        r = self.state("GBP_BILL_1Y.csv", date(2026, 12, 10), datetime(2026, 12, 15, 12, tzinfo=timezone.utc))
        self.assertEqual(r["expected_obs"], "2026-12-11")
        self.assertEqual(r["state"], "OVERDUE")

    def test_after_the_pause_missing_data_is_late_again(self):
        # miércoles 6-ene 12:00Z: la BoE reanuda el 4-ene con la curva del 18-dic y los días intermedios; la del 4-ene
        # se publica el 5-ene (exigible al acabar el 5). Faltan 18-dic y 4-ene: STALE, con 4-ene como última exigible.
        r = self.state("GBP_BILL_1Y.csv", date(2026, 12, 17), datetime(2027, 1, 6, 12, tzinfo=timezone.utc))
        self.assertEqual(r["expected_obs"], "2027-01-04")
        self.assertEqual(r["state"], "STALE")
        self.assertIn("2026-12-18", r["missing"])

    def test_pause_calendar_rows_cite_the_official_page(self):
        rows = [l for l in (ROOT / "sources" / "calendars.csv").read_text(encoding="utf-8").splitlines()
                if l.startswith("BOE_CURVE_PAUSE,")]
        self.assertEqual(len(rows), 7)
        self.assertTrue(all("https://www.bankofengland.co.uk/statistics/yield-curves" in l for l in rows))


if __name__ == "__main__":
    unittest.main()
