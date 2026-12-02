"""t454u / t457u · orden de Sander 2-dic-2026: un mismo aviso no llega dos veces el mismo día desde jobs distintos.

t457u opción 1: el control solo frena un reenvío cuando el texto cambia en fechas, cifras, shas o el
sufijo «— su registro ya no existe»; un cambio de estado de verdad sí se reenvía. No se toca ningún test existente.

watch_state.json es una foto derivada que refrescan varios jobs (decisión t421u); el control «ya avisado hoy»
vive en ella (notified_day por clave, día de Africa/Malabo) y el doctor guarda {"day","digest"} de su último aviso.
"""
import json
import os
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "scripts", "tools"))
from g8common.notify import AlertBook, _norm  # noqa: E402
import agent_doctor as AD  # noqa: E402

WAT = timezone(timedelta(hours=1))
K = "proxy:active:NZD_CASH_ON"
TXT = "G8 · NZD_CASH_ON: PROXY activo = NZD_OCR del 2026-11-13 al %s."


def ts(day, hh, mm=0):
    return datetime(2026, 12, day, hh, mm, tzinfo=WAT).timestamp()


class YaAvisadoHoy(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "watch_state.json")

    def tearDown(self):
        self.tmp.cleanup()

    def job(self, alerts, now):
        """Un job distinto: abre el fichero de nuevo, planifica, «envía» todo y guarda."""
        book = AlertBook(self.path, daily_guard=True)
        plan = book.plan(alerts, now)
        book.commit(alerts, {k for _, k, _ in plan}, now, [])
        return plan

    def test_1_mismo_dia_solo_cambia_el_texto_otro_job_no_reenvia(self):
        self.assertEqual([("NEW", K, TXT % "2026-11-30")], self.job({K: TXT % "2026-11-30"}, ts(1, 8, 43)))
        self.assertEqual([], self.job({K: TXT % "2026-11-26"}, ts(1, 22, 34)))
        st = json.load(open(self.path, encoding="utf-8"))
        self.assertEqual(TXT % "2026-11-26", st["active"][K]["text"])
        self.assertEqual(ts(1, 8, 43), st["active"][K]["sent_ts"])
        self.assertEqual("2026-12-01", st["notified_day"][K]["day"])

    def test_2_al_dia_siguiente_vuelve_lo_normal(self):
        self.job({K: TXT % "2026-11-30"}, ts(1, 8, 43))
        self.assertEqual([("NEW", K, TXT % "2026-12-01")], self.job({K: TXT % "2026-12-01"}, ts(2, 3, 21)))
        self.assertEqual([("REMIND", K, TXT % "2026-12-01")], self.job({K: TXT % "2026-12-01"}, ts(3, 4, 0)))

    def test_3_otra_clave_el_mismo_dia_si_sale(self):
        self.job({"proxy:late2:SONIA": "SONIA 2 d.h."}, ts(2, 3, 21))
        plan = self.job({"proxy:late2:SONIA": "SONIA 2 d.h.", "proxy:late3:SONIA": "SONIA 3 d.h."}, ts(2, 18, 13))
        self.assertEqual([("NEW", "proxy:late3:SONIA", "SONIA 3 d.h.")], plan)

    def test_4_resolved_sale_y_la_reaparicion_del_mismo_dia_no(self):
        self.job({K: TXT % "2026-11-30"}, ts(1, 8, 43))
        self.assertEqual([("RESOLVED", K, TXT % "2026-11-30")], self.job({}, ts(1, 11, 12)))
        self.assertEqual([], self.job({K: TXT % "2026-11-30"}, ts(1, 22, 35)))
        st = json.load(open(self.path, encoding="utf-8"))
        self.assertEqual(ts(1, 11, 12), st["active"][K]["sent_ts"])   # no queda como «nunca enviada»
        self.assertEqual([], self.job({K: TXT % "2026-11-30"}, ts(1, 23, 0)))

    def test_5_frontera_del_dia_en_malabo(self):
        # t457u opción 1: los textos de ejemplo solo cambian en fechas (parte volátil).
        self.job({K: TXT % "2026-11-26"}, ts(2, 23, 30))
        self.assertEqual([], self.job({K: TXT % "2026-11-30"}, ts(2, 23, 50)))
        # 00:30 WAT ya es otro día (aunque en UTC sigue siendo el 2-dic a las 23:30Z)
        self.assertEqual([("NEW", K, TXT % "2026-12-01")], self.job({K: TXT % "2026-12-01"}, ts(3, 0, 30)))
        st = json.load(open(self.path, encoding="utf-8"))
        self.assertEqual({K: {"day": "2026-12-03", "ts": ts(3, 0, 30)}}, st["notified_day"])

    def test_5b_cambio_de_estado_real_si_se_reenvia(self):
        # t457u opción 1: «sigue abierta: aplazada…» no es volátil; sí se reenvía el mismo día.
        k = "actions:fetch_tona:fail"
        base = ("Actions fetch_tona: descarga fallida — FAIL_TRANSIENT HTTP 503 "
                "(https://www.stat-search.boj.or.jp/api). Se conserva lo publicado.")
        abierto = base + (" — sigue abierta: la última ejecución quedó aplazada por el proveedor "
                          "(Retry-After); sin descarga correcta posterior")
        self.assertEqual([("NEW", k, base)], self.job({k: base}, ts(1, 8, 0)))
        self.assertEqual([("NEW", k, abierto)], self.job({k: abierto}, ts(1, 9, 5)))

    def test_6_doctor_mismo_dia_y_mismo_digest_no_envia(self):
        data = self.tmp.name
        os.makedirs(os.path.join(data, "_ingest"), exist_ok=True)
        with open(os.path.join(data, "_ingest", "watch_state.json"), "w", encoding="utf-8") as fh:
            json.dump({"active": {K: {"text": "x", "sent_ts": 1}}, "pending": []}, fh)
        sent = []
        fake = types.ModuleType("notify_telegram")
        fake.send = lambda text: sent.append(text) or True
        diag = {"incidents": [{"id": "SONIA.csv", "state": "LATE", "priority_label": "1º Diaria", "detail": "x"}]}

        def run(day, d):
            with mock.patch.dict(sys.modules, {"notify_telegram": fake}), \
                    mock.patch.object(AD, "collect_diagnosis", return_value=d), \
                    mock.patch.object(AD, "_malabo_today", return_value=day), \
                    mock.patch("sys.stdout", new_callable=lambda: open(os.devnull, "w")):
                AD.main(["--data-dir", data, "--send-telegram", "--telegram-summary"])

        run("2026-12-02", diag)
        run("2026-12-02", dict(diag))                                   # mismo día, mismo digest
        self.assertEqual(1, len(sent))
        run("2026-12-02", {"incidents": diag["incidents"] + [{"id": "FLOOR_CAD.csv", "state": "LATE",
                                                               "priority_label": "1º Diaria"}]})
        self.assertEqual(2, len(sent))                                  # digest distinto
        run("2026-12-03", {"incidents": diag["incidents"] + [{"id": "FLOOR_CAD.csv", "state": "LATE",
                                                               "priority_label": "1º Diaria"}]})
        self.assertEqual(3, len(sent))                                  # otro día
        st = json.load(open(os.path.join(data, "_ingest", "watch_state.json"), encoding="utf-8"))
        self.assertEqual("2026-12-03", st["doctor"]["day"])
        self.assertIn(K, st["active"])                                  # no borra el resto de la foto


    def test_7_norm_no_trata_acabada_como_sha(self):
        # t458u: «acabada» / «decaded» son palabras con letras a-f, no shas; los textos son distintos → se reenvía.
        a = "G8 · aviso: descarga acabada sin dato oficial."
        b = "G8 · aviso: descarga decaded sin dato oficial."
        self.assertNotEqual(_norm(a), _norm(b))
        self.assertEqual(_norm("commits 20fe7fc3, 87ca058b"), _norm("commits abcdef1, 12345678"))
        self.assertEqual(_norm("al 2026-11-26"), _norm("al 2026-11-30"))
        self.assertEqual([("NEW", "k", a)], self.job({"k": a}, ts(1, 8, 0)))
        self.assertEqual([("NEW", "k", b)], self.job({"k": b}, ts(1, 9, 0)))


if __name__ == "__main__":
    unittest.main()
