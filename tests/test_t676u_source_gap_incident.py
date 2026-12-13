"""t676u (OWNER 13-dic-2026): el hueco de fuente de la BoE (sin el punto 0.5Y) es una incidencia visible, no CURRENT.

- SOURCE_GAP cuenta como incidencia en health.json (is_counted_issue) y lo ven el panel y los bots.
- Vuelta automática: cuando la BoE vuelve a publicar el 0.5Y y la ingesta lo recoge, el motor de frescura da CURRENT,
  refine() no interviene y la incidencia se cierra sin intervención.
- Aviso: UNA vez al abrir (NEW) y UNA vez al cerrar (RESOLVED); ni recordatorio diario ni reapertura por el «esperado».
  Estado «ya avisado»: AlertBook en data/_ingest/health_alert_state.json.
Pruebas de LÓGICA con el fixture fijo tests/fixtures/t667u_boe_gap/ (t634u): nunca datos vivos.
"""
import json
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import health_evidence as HE  # noqa: E402
import health_monitor as HM  # noqa: E402
from g8common import notify  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "t667u_boe_gap" / "data"
NOW = datetime(2026, 12, 13, 9, 0, tzinfo=timezone.utc)


def gap_item(file, **kw):
    if file == "GBP_BILL_6M.csv":
        it = {"file": file, "state": "STALE", "status": "LATE", "have_max": "2026-12-04", "expected_obs": "2026-12-10",
              "flags": ["CAUSA_CONSULTADA_SIN_NOVEDAD", "RULE_PROVISIONAL"]}
    else:
        it = {"file": file, "state": "STALE", "status": "LATE", "have_max": "2026-12-04", "expected_obs": "2026-12-04",
              "flags": ["INPUT_VERSION_UNKNOWN"]}
    it.update(kw)
    return it


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        shutil.copytree(FIX, self.root / "data")
        (self.root / "sources").mkdir()
        shutil.copyfile(ROOT / "sources" / "calendars.csv", self.root / "sources" / "calendars.csv")

    def refine(self, item, now=NOW):
        HE.refine(self.root, now, item, {})
        return item


class GapIsAnIncident(Base):
    def test_both_series_are_counted_issues(self):
        items = [self.refine(gap_item("GBP_BILL_6M.csv")), self.refine(gap_item("ACM_G8_GBP.csv"))]
        self.assertEqual([x["status"] for x in items], ["SOURCE_GAP", "SOURCE_GAP"])
        self.assertTrue(all(HM.is_counted_issue(x) for x in items))
        self.assertEqual([x["have_max"] for x in items], ["2026-12-04", "2026-12-04"])   # el dato del 4-dic se ve

    def test_current_is_not_an_issue(self):
        self.assertFalse(HM.is_counted_issue({"file": "GBP_BILL_1Y.csv", "status": "CURRENT", "state": "CURRENT"}))


class AutoReturn(Base):
    """La BoE vuelve a publicar el 0.5Y: se añaden filas con valor y la hoja ya no trae huecos."""

    def boe_returns(self):
        p = self.root / "data" / "GBP_BILL_6M.csv"
        extra = "".join("%s,4.3%d,4.3%d,4.3%d,4.3%d,0\n" % (d, i, i, i, i) for i, d in enumerate(("20261207", "20261208", "20261209", "20261210")))
        p.write_text(p.read_text() + extra)
        acm = self.root / "data" / "ACM_G8_GBP.csv"
        acm.write_text(acm.read_text().replace("_FFILL", ""))
        ev = self.root / "data" / "_ingest" / "source_gaps" / "GBP_BILL_6M.json"
        doc = json.loads(ev.read_text())
        doc["blank_dates"] = []
        ev.write_text(json.dumps(doc))

    def test_series_return_to_current_by_themselves(self):
        self.boe_returns()
        # el motor de frescura (no el hueco) da CURRENT con el 10-dic ya ingerido; refine() solo actúa sobre LATE
        six = self.refine(gap_item("GBP_BILL_6M.csv", status="CURRENT", state="CURRENT", have_max="2026-12-10",
                                   expected_obs="2026-12-10", flags=[]))
        acm = self.refine(gap_item("ACM_G8_GBP.csv", status="CURRENT", state="CURRENT", have_max="2026-12-10",
                                   expected_obs="2026-12-10", flags=[]))
        for it in (six, acm):
            self.assertEqual((it["status"], it["state"]), ("CURRENT", "CURRENT"))
            self.assertNotIn("BOE_0_5Y_NOT_PUBLISHED", it["flags"])
            self.assertFalse(HM.is_counted_issue(it))

    def test_value_published_but_not_ingested_is_late_not_gap(self):
        self.boe_returns()
        p = self.root / "data" / "GBP_BILL_6M.csv"
        p.write_text("".join(l + "\n" for l in p.read_text().splitlines() if not l.startswith(("20261209", "20261210"))))
        it = self.refine(gap_item("GBP_BILL_6M.csv"))
        self.assertEqual(it["status"], "LATE")          # fallo nuestro, no hueco de la fuente: sigue siendo incidencia normal


class OneNoticeOpenOneClose(Base):
    def run_day(self, book_path, issues, when):
        book = notify.AlertBook(str(book_path))
        alerts, no_remind = HM.alert_texts(issues)
        plan = book.plan(alerts, when.timestamp(), no_remind=no_remind)
        book.commit(alerts, {key for kind, key, _text in plan if kind in ("NEW", "REMIND")}, when.timestamp(), [])
        return plan

    def gap_issues(self, expected6):
        # Una vez abierto el hueco, cada pasada trae el mismo SOURCE_GAP pero el «esperado» avanza con el calendario.
        six = self.refine(gap_item("GBP_BILL_6M.csv"))
        six["expected_obs"] = expected6
        acm = self.refine(gap_item("ACM_G8_GBP.csv"))
        return [six, acm]

    def test_one_notice_when_opening_none_on_the_following_days_one_when_closing(self):
        state = self.root / "health_alert_state.json"
        t0 = datetime(2026, 12, 13, 9, 0, tzinfo=timezone.utc)
        opened = self.run_day(state, self.gap_issues("2026-12-10"), t0)
        self.assertEqual(sorted((k, key) for k, key, _ in opened), [("NEW", "ACM_G8_GBP.csv"), ("NEW", "GBP_BILL_6M.csv")])
        # días siguientes (cada 12 h, el «esperado» avanza cada día): ni recordatorio ni reapertura
        for h in range(12, 24 * 6, 12):
            plan = self.run_day(state, self.gap_issues("2026-12-%02d" % (10 + h // 24)), t0 + timedelta(hours=h))
            self.assertEqual(plan, [], h)
        # la BoE vuelve: las series dejan de estar en issues → un solo aviso de cierre cada una
        closed = self.run_day(state, [], t0 + timedelta(days=7))
        self.assertEqual(sorted(k for k, _, _ in closed), ["RESOLVED", "RESOLVED"])
        self.assertEqual(self.run_day(state, [], t0 + timedelta(days=8)), [])
        self.assertEqual(self.run_day(state, [], t0 + timedelta(days=9)), [])

    def test_other_issues_keep_their_daily_reminder(self):
        state = self.root / "health_alert_state.json"
        t0 = datetime(2026, 12, 13, 9, 0, tzinfo=timezone.utc)
        late = [{"file": "X.csv", "status": "LATE", "have_max": "2026-12-01", "expected_obs": "2026-12-02"}]
        self.assertEqual([k for k, _, _ in self.run_day(state, late, t0)], ["NEW"])
        self.assertEqual([k for k, _, _ in self.run_day(state, late, t0 + timedelta(hours=25))], ["REMIND"])

    def test_alert_text_has_no_volatile_fields(self):
        alerts, no_remind = HM.alert_texts(self.gap_issues("2026-12-10"))
        other, _ = HM.alert_texts(self.gap_issues("2026-12-31"))
        self.assertEqual(alerts, other)
        self.assertEqual(no_remind, {"GBP_BILL_6M.csv", "ACM_G8_GBP.csv"})
        self.assertIn("2026-12-04", alerts["GBP_BILL_6M.csv"])


if __name__ == "__main__":
    unittest.main()
