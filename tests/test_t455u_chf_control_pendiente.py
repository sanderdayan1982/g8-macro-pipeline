"""Regresión de frescura del control CHF."""
# orden Sander 2-dic-2026 t455u

import json
import os
from datetime import datetime
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import health_monitor as HM  # noqa: E402

CONTROL = "CHF_CURVE_MONTH_END_CONTROL.csv"
MONTHLY = "CHF_SPOT_10Y.csv"
OCT = "2026-10-30"
NOV = "2026-11-30"


class ControlCHFPendiente(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "sources").symlink_to(ROOT / "sources", target_is_directory=True)
        (self.root / "data" / "_ingest").mkdir(parents=True)
        self.git("init", "-q")
        self.git("config", "user.name", "Prueba")
        self.git("config", "user.email", "prueba@example.invalid")
        self.write_monthly(OCT)
        self.write_control(OCT)
        self.commit("2026-11-03T08:00:00Z")

    def git(self, *args, env=None):
        subprocess.run(["git", *args], cwd=self.root, env=env, check=True, capture_output=True)

    def commit(self, instant):
        self.git("add", "data")
        env = dict(os.environ, GIT_AUTHOR_DATE=instant, GIT_COMMITTER_DATE=instant)
        self.git("commit", "-qm", "Datos de prueba", env=env)

    def write_monthly(self, obs):
        (self.root / "data" / MONTHLY).write_text(
            f"Date,Value\n{OCT},0.5\n" + (f"{obs},0.583\n" if obs != OCT else ""),
            encoding="utf-8",
        )

    def write_control(self, obs):
        (self.root / "data" / CONTROL).write_text(
            f"Date,TenorY,SNB1A,RENDEIDUEBD,Diff_bp\n{obs},10,0.6,0.583,1.7\n",
            encoding="utf-8",
        )

    def publish_monthly(self, instant="2026-12-01T18:31:03Z"):
        self.write_monthly(NOV)
        self.commit(instant)

    def health(self, instant):
        plan = HM.notify.AlertBook.plan
        with (patch.object(HM, "ROOT", self.root),
              patch.dict(os.environ, {"G8_NO_SEND": "0"}),
              patch.object(HM.notify.AlertBook, "plan", autospec=True, side_effect=plan) as book_plan,
              patch.object(HM.notify, "send", return_value="SENT") as send):
            self.assertEqual(HM.main(["--at", instant, "--notify"]), 0)
            alerts = book_plan.call_args.args[1]
            self.messages = [call.args[0] for call in send.call_args_list]
        report = json.loads((self.root / "data/_ingest/health.json").read_text(encoding="utf-8"))
        control = next(item for item in report["feeds"] if item["file"] == CONTROL)
        self.assertEqual(control["expected_obs"], NOV)
        return control, {item["file"] for item in report["issues"]}, alerts

    def assert_pending(self, instant):
        control, issues, alerts = self.health(instant)
        self.assertEqual((control["status"], control["state"], control["have_max"]),
                         ("PENDING", "DUE", OCT))
        self.assertNotIn(CONTROL, issues)
        self.assertNotIn(CONTROL, alerts)
        return control

    def test_0222_utc_espera_el_turno(self):
        self.publish_monthly()
        self.assert_pending("2026-12-02T02:22:00Z")

    def test_una_alerta_previa_no_genera_aviso_de_resolucion_mientras_espera(self):
        self.publish_monthly()
        ledger = self.root / "data/_ingest/health_alert_state.json"
        ledger.write_text(json.dumps({"active": {
            CONTROL: {"text": f"{CONTROL}: LATE", "sent_ts": 1796178125},
        }}), encoding="utf-8")
        self.assert_pending("2026-12-02T02:22:00Z")
        self.assertNotIn(CONTROL, "\n".join(self.messages))
        self.assertNotIn(CONTROL, json.loads(ledger.read_text(encoding="utf-8"))["active"])

    def test_con_margen_vencido_es_tarde(self):
        self.publish_monthly()
        self.assert_pending("2026-12-02T08:14:59Z")
        control, issues, alerts = self.health("2026-12-02T12:00:00Z")
        self.assertEqual((control["status"], control["state"]), ("LATE", "OVERDUE"))
        self.assertIn(CONTROL, issues)
        self.assertIn(CONTROL, alerts)

    def test_con_el_cierre_en_el_control_esta_al_dia(self):
        self.publish_monthly()
        self.write_control(NOV)
        self.commit("2026-12-02T07:50:00Z")
        control, issues, alerts = self.health("2026-12-02T12:00:00Z")
        self.assertEqual((control["status"], control["have_max"]), ("CURRENT", NOV))
        self.assertNotIn(CONTROL, issues)
        self.assertNotIn(CONTROL, alerts)

    def test_sin_cierre_mensual_sigue_pendiente(self):
        control = self.assert_pending("2026-12-02T12:00:00Z")
        self.assertIn("rendeiduebd", control["reason"])

    def test_llegada_mensual_despues_del_turno(self):
        self.publish_monthly("2026-12-02T07:46:00Z")
        self.assert_pending("2026-12-02T12:00:00Z")
        control, _, _ = self.health("2026-12-03T08:15:00Z")
        self.assertEqual(control["status"], "LATE")

    def test_sin_historial_usa_el_turno_posterior_a_la_publicacion_nominal(self):
        self.publish_monthly()
        with patch.object(HM.F.TreeSource, "read_at", return_value=None):
            self.assert_pending("2026-12-02T08:14:59Z")
            control, issues, alerts = self.health("2026-12-02T08:15:00Z")
        self.assertEqual((control["status"], control["state"]), ("LATE", "OVERDUE"))
        self.assertIn("Historial de llegada sin confirmar", control["reason"])
        self.assertIn(CONTROL, issues)
        self.assertIn(CONTROL, alerts)

    def test_sin_insumo_mensual_vence_un_dia_habil_despues_del_plazo_nominal(self):
        self.assert_pending("2026-12-02T14:29:59Z")
        control, issues, alerts = self.health("2026-12-02T14:30:00Z")
        self.assertEqual((control["status"], control["state"]), ("LATE", "OVERDUE"))
        self.assertEqual(control["cause"], "INSUMO_MENSUAL_ATRASADO")
        self.assertIn(CONTROL, issues)
        self.assertIn(CONTROL, alerts)

    def test_historial_parcial_no_reabre_la_espera_vencida(self):
        self.publish_monthly("2026-12-02T09:00:00Z")
        read_at = HM.F.TreeSource.read_at
        first_snapshot = datetime.fromisoformat("2026-12-02T09:00:00+00:00")

        def read_partial(src, name, instant):
            if instant < first_snapshot:
                return None
            return read_at(src, name, instant)

        with patch.object(HM.F.TreeSource, "read_at", read_partial):
            for instant in ("2026-12-02T12:00:00Z", "2026-12-03T07:46:00Z"):
                with self.subTest(instant=instant):
                    control, _, _ = self.health(instant)
                    self.assertEqual((control["status"], control["state"]), ("LATE", "OVERDUE"))
                    self.assertIn("Historial de llegada sin confirmar", control["reason"])

    def test_un_nuevo_mes_no_reinicia_la_espera_por_el_insumo(self):
        report = HM.build(self.root, datetime.fromisoformat("2027-01-04T15:00:00+00:00"))
        control = next(item for item in report["feeds"] if item["file"] == CONTROL)
        self.assertGreater(control["expected_obs"], NOV)
        self.assertEqual((control["status"], control["cause"]), ("LATE", "INSUMO_MENSUAL_ATRASADO"))
