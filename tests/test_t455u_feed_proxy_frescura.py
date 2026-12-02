# orden Sander 2-dic-2026 t455u
import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import feed_proxy as FP  # noqa: E402

DOS_DIC = date(2026, 12, 2)
ACTIVO_NZD = "proxy:active:NZD_CASH_ON"
HISTORICO_NZD = (
    "Date,Value,Status,Source,ProxyDate\n"
    "2026-11-24,2.75,PROXY,NZD_OCR,2026-11-13\n"
    "2026-11-25,2.82,,,\n"
    "2026-11-26,2.75,PROXY,NZD_OCR,2026-11-20\n"
    "2026-11-27,2.82,,,\n"
    "2026-11-30,2.81,,,\n"
)


class FrescuraFeedProxy(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "data").mkdir()
        (self.root / "sources").mkdir()
        for nombre in ("calendars.csv", "freshness_rules.csv", "registry.csv", "substitutes.csv"):
            shutil.copyfile(ROOT / "sources" / nombre, self.root / "sources" / nombre)

    def escribir(self, feed, texto):
        (self.root / "data" / (feed + ".csv")).write_text(texto, encoding="utf-8")

    def alertas(self, fecha):
        alertas = {}
        FP.check_for_ingest_watch(self.root, fecha, alertas, [])
        self.assertNotIn("proxy:error", alertas)
        return alertas

    def test_proxy_historico_no_activa_ni_rellena(self):
        self.escribir("NZD_CASH_ON", HISTORICO_NZD)
        self.escribir("NZD_OCR", "Date,Value\n2026-11-20,2.75\n")

        self.assertNotIn(ACTIVO_NZD, self.alertas(DOS_DIC))
        _, escritos, _ = FP.watch(self.root, DOS_DIC, apply=True)
        self.assertEqual(escritos, {})
        self.assertEqual((self.root / "data/NZD_CASH_ON.csv").read_text(), HISTORICO_NZD)

    def test_proxy_posterior_estable_hasta_el_retorno_oficial(self):
        self.escribir("NZD_OCR", "Date,Value\n2026-11-20,2.75\n")
        self.escribir("NZD_CASH_ON", HISTORICO_NZD + "2026-12-01,2.75,PROXY,NZD_OCR,2026-11-20\n")

        primera = self.alertas(DOS_DIC)[ACTIVO_NZD]
        siguiente = date(2026, 12, 3)
        self.assertEqual(self.alertas(siguiente)[ACTIVO_NZD], primera)
        _, escritos, _ = FP.watch(self.root, siguiente, apply=True)
        relleno = escritos["NZD_CASH_ON.csv"].decode("utf-8")
        self.assertIn("2026-12-02,2.75,PROXY", relleno)
        self.escribir("NZD_CASH_ON", relleno + "2026-12-03,2.82,,,\n")
        self.assertNotIn(ACTIVO_NZD, self.alertas(date(2026, 12, 4)))

    def test_publicaciones_mensuales_sin_alertas_diarias(self):
        for feed in ("CHF_SPOT_10Y", "CHF_CPI_YOY"):
            self.escribir(feed, "Date,Value\n2026-11-30,0.583\n")

        for dia in range(2, 32):
            with self.subTest(dia=dia):
                alertas = self.alertas(date(2026, 12, dia))
                for feed in ("CHF_SPOT_10Y", "CHF_CPI_YOY"):
                    self.assertNotIn(f"proxy:late2:{feed}", alertas)
                    self.assertNotIn(f"proxy:late3:{feed}", alertas)

    def test_lags_de_floor_cad_y_sonia(self):
        self.escribir("FLOOR_CAD", "Date,Value\n2026-11-30,2.50\n")
        self.escribir("SONIA", "Date,Value\n2026-11-27,3.9859\n")

        alertas = self.alertas(DOS_DIC)
        for feed in ("FLOOR_CAD", "SONIA"):
            self.assertNotIn(f"proxy:late2:{feed}", alertas)
            self.assertNotIn(f"proxy:late3:{feed}", alertas)

        self.escribir("SONIA", "Date,Value\n2026-11-20,3.9859\n")
        self.assertIn("proxy:late3:SONIA", self.alertas(DOS_DIC))

    def test_publicador_usa_ultima_fecha_oficial_para_detener_relleno(self):
        anterior = HISTORICO_NZD.split("2026-11-27")[0]
        sub = next(s for s in FP.load_substitutes(self.root) if s.feed_id == "NZD_CASH_ON")
        cals = FP.SC.load_calendars(self.root)
        oficial = FP.official_csv_bytes(HISTORICO_NZD).decode("utf-8")
        contenido, eventos, _ = FP.apply_one(
            self.root, sub, cals, DOS_DIC, file_text=anterior,
            official_text=oficial, sub_text="Date,Value\n2026-11-20,2.75\n",
        )
        self.assertEqual(contenido.decode("utf-8"), HISTORICO_NZD)
        self.assertNotIn(ACTIVO_NZD, {e.key for e in eventos})
