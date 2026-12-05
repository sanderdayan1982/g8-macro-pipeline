"""t488u + t489u: consulta única de solo lectura a Databento (get_cost con tope < 5 USD).

Tests nuevos. No modifican ningún test existente. Sin red, sin clave real.
«t489u · orden expresa de Sander 5-dic-2026: consulta única a Databento con tope < 5 USD.»
"""
import io
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "tools"))
sys.path.insert(0, str(ROOT / "scripts"))

import databento_oi_probe as P  # noqa: E402
import cme_options_collector as C  # noqa: E402

WORKFLOW = ROOT / ".github" / "workflows" / "databento_oi_probe.yml"
SCRIPT = ROOT / "scripts" / "tools" / "databento_oi_probe.py"
KEY = "db-SENTINELKEY1234567890abcdefghij"

HEADER = "ts_recv,ts_event,rtype,publisher_id,instrument_id,ts_ref,price,quantity,sequence,ts_in_delta,stat_type,channel_id,update_action,stat_flags,symbol"


def _row(stat, ts_ref, qty, symbol, recv="2026-12-04T05:31:07.123456789Z", price="1.987654"):
    return "%s,%s,24,1,111,%s,%s,%s,9,0,%s,0,1,0,%s" % (recv, recv, ts_ref, price, qty, stat, symbol)


def _csv(*rows):
    return "\n".join([HEADER, *rows]) + "\n"


REF = "2026-12-03T00:00:00.000000000Z"
NONZERO = _csv(
    _row("9", REF, "7654321", "EUUZ6 C1100", recv="2026-12-04T05:31:07.123456789Z"),
    _row("9", REF, "8123456", "EUUZ6 P1050", recv="2026-12-04T05:44:59.000000000Z"),
    _row("3", REF, "5555555", "EUUZ6 C1100", price="0.012345"),
)


class FakeApi:
    def __init__(self, cost="0.4321", bodies=None, avail="2026-12-05T20:00:00.000000000Z", fail=None):
        self.cost = cost
        self.bodies = bodies or {}
        self.avail = avail
        self.fail = fail
        self.calls = []

    def __call__(self, endpoint, params):
        self.calls.append((endpoint, dict(params)))
        if self.fail == endpoint:
            return 403, ""
        if endpoint == "metadata.get_dataset_range":
            return 200, '{"start":"2010-06-06T00:00:00.000000000Z","end":"%s"}' % self.avail
        if endpoint == "metadata.get_cost":
            return 200, self.cost
        if endpoint == "timeseries.get_range":
            return 200, self.bodies.get(params["symbols"], _csv())
        raise AssertionError(endpoint)

    def n(self, endpoint):
        return sum(1 for e, _ in self.calls if e == endpoint)


def _run(api, **kw):
    out = io.StringIO()
    rc = P.run(api, out=out, **kw)
    return rc, out.getvalue()


class ParadaPorCoste(unittest.TestCase):
    def test_cinco_exacto_para(self):
        for cost in ("5.00", "5", "5.0000", "5.0001", "7.5", "120.25"):
            api = FakeApi(cost=cost)
            rc, text = _run(api)
            self.assertEqual(rc, 0, cost)
            self.assertIn("coste ≥ 5 USD: no se consulta", text)
            self.assertEqual(api.n("timeseries.get_range"), 0, cost)

    def test_parada_no_dice_nada_mas(self):
        rc, text = _run(FakeApi(cost="5.00"))
        lines = text.strip().splitlines()
        self.assertEqual(len(lines), 3)   # cabecera, coste, parada
        self.assertTrue(lines[-1].endswith("coste ≥ 5 USD: no se consulta"))
        self.assertNotIn("OI 3-dic", text)

    def test_menos_de_cinco_consulta(self):
        for cost in ("0", "0.0000", "0.4321", "4.99", "4.9999"):
            api = FakeApi(cost=cost, bodies={"EUU.OPT": NONZERO})
            rc, text = _run(api)
            self.assertEqual(rc, 0, cost)
            self.assertEqual(api.n("timeseries.get_range"), 6, cost)
            self.assertNotIn("no se consulta", text)

    def test_coste_exacto_en_el_log(self):
        rc, text = _run(FakeApi(cost="0.4321"))
        self.assertIn("get_cost = 0.4321 USD", text)
        rc, text = _run(FakeApi(cost="5.00"))
        self.assertIn("get_cost = 5.00 USD", text)

    def test_get_cost_unico_con_los_seis_padres(self):
        api = FakeApi(cost="1.5")
        _run(api)
        self.assertEqual(api.n("metadata.get_cost"), 1)
        params = [p for e, p in api.calls if e == "metadata.get_cost"][0]
        self.assertEqual(params["schema"], "statistics")
        self.assertEqual(sorted(params["symbols"].split(",")), sorted(P.PRODUCTS))
        self.assertEqual(params["stype_in"], "parent")
        self.assertEqual(params["start"], "2026-12-03")
        self.assertEqual(params["end"], "2026-12-05T12:00:00")

    def test_coste_no_numerico_o_http_error_falla_sin_consultar(self):
        api = FakeApi(cost="oops")
        with self.assertRaises(P.ProbeError):
            _run(api)
        self.assertEqual(api.n("timeseries.get_range"), 0)
        api = FakeApi(fail="metadata.get_cost")
        with self.assertRaises(P.ProbeError):
            _run(api)
        self.assertEqual(api.n("timeseries.get_range"), 0)

    def test_ventana_se_recorta_al_fin_disponible(self):
        api = FakeApi(avail="2026-12-05T08:00:00.000000000Z")
        rc, text = _run(api)
        params = [p for e, p in api.calls if e == "metadata.get_cost"][0]
        self.assertEqual(params["end"], "2026-12-05T07:59:00")
        self.assertIn("ventana recortada", text)


class MismaFuenteQueElColector(unittest.TestCase):
    def test_dataset_y_simbologia(self):
        self.assertEqual(P.DATASET, C.DATASET)
        self.assertEqual(P.STAT_OI, C.STAT_OI)
        self.assertEqual(P.BASE, C.BASE)
        collector_parents = set(C.OPT_PARENTS + C.FUT_PARENTS)
        self.assertEqual(set(P.PRODUCTS), {"EUU.OPT", "JPU.OPT", "GBU.OPT", "6E.FUT", "6J.FUT", "6S.FUT"})
        self.assertTrue(set(P.PRODUCTS) <= collector_parents)

    def test_get_range_igual_que_el_colector(self):
        api = FakeApi()
        _run(api)
        calls = [p for e, p in api.calls if e == "timeseries.get_range"]
        self.assertEqual([c["symbols"] for c in calls], P.PRODUCTS)
        for c in calls:
            self.assertEqual(c["dataset"], "GLBX.MDP3")
            self.assertEqual(c["schema"], "statistics")
            self.assertEqual(c["stype_in"], "parent")
            self.assertEqual(c["start"], "2026-12-03")
            self.assertEqual(c["encoding"], "csv")

    def test_colector_sin_tocar(self):
        # El probe importa constantes del colector; no lo modifica.
        self.assertEqual(C.STAT_OI, "9")


class CeroNoCero(unittest.TestCase):
    def test_cero_sin_filas(self):
        rc, text = _run(FakeApi())
        for p in P.PRODUCTS:
            self.assertIn("%s · OI 3-dic: cero" % p, text)

    def test_no_cero_con_llegada(self):
        rc, text = _run(FakeApi(bodies={"EUU.OPT": NONZERO}))
        line = [l for l in text.splitlines() if "EUU.OPT" in l][0]
        self.assertIn("OI 3-dic: no cero", line)
        self.assertIn("2026-12-04 05:31Z–05:44Z (06:31–06:44 WAT)", line)
        self.assertIn("después de las 06:00Z del colector: no", line)
        self.assertIn("JPU.OPT · OI 3-dic: cero", text)

    def test_llegada_despues_de_la_ventana_del_colector(self):
        late = _csv(_row("9", REF, "10", "EUUZ6 C1100", recv="2026-12-04T09:15:00.000000000Z"))
        rc, text = _run(FakeApi(bodies={"6E.FUT": late}))
        line = [l for l in text.splitlines() if "6E.FUT" in l][0]
        self.assertIn("(10:15–10:15 WAT)", line)
        self.assertIn("colector: sí", line)

    def test_solo_cuenta_oi_de_la_sesion(self):
        other = _csv(_row("9", "2026-12-02T00:00:00.000000000Z", "99", "EUUZ6 C1100"),
                     _row("9", "2026-12-04T00:00:00.000000000Z", "99", "EUUZ6 C1100"))
        rc, text = _run(FakeApi(bodies={"EUU.OPT": other}))
        self.assertIn("EUU.OPT · OI 3-dic: cero", text)

    def test_cantidad_cero_es_cero(self):
        zero = _csv(_row("9", REF, "0", "EUUZ6 C1100"), _row("9", REF, "", "EUUZ6 P1100"))
        rc, text = _run(FakeApi(bodies={"EUU.OPT": zero}))
        self.assertIn("EUU.OPT · OI 3-dic: cero", text)

    def test_settle_y_volumen_no_cuentan_como_oi(self):
        other = _csv(_row("3", REF, "10", "EUUZ6 C1100"), _row("6", REF, "10", "EUUZ6 C1100"))
        rc, text = _run(FakeApi(bodies={"EUU.OPT": other}))
        self.assertIn("EUU.OPT · OI 3-dic: cero", text)

    def test_spreads_no_cuentan(self):
        sp = _csv(_row("9", REF, "10", "6EH7-6EZ6"), _row("9", REF, "10", "UD:1T: GN 0001"))
        rc, text = _run(FakeApi(bodies={"6E.FUT": sp}))
        self.assertIn("6E.FUT · OI 3-dic: cero", text)

    def test_esquema_distinto_falla(self):
        with self.assertRaises(P.ProbeError):
            _run(FakeApi(bodies={"EUU.OPT": "a,b\n1,2\n"}))


class SinCifrasDeMercado(unittest.TestCase):
    def test_ninguna_cifra_de_mercado_en_la_salida(self):
        bodies = {p: NONZERO for p in P.PRODUCTS}
        rc, text = _run(FakeApi(bodies=bodies))
        for secret in ("7654321", "8123456", "5555555", "1.987654", "0.012345", "1100", "1050", "123456789"):
            self.assertNotIn(secret, text)
        rest = text
        for pattern in P._ALLOWED:
            rest = re.sub(pattern, "", rest)
        self.assertIsNone(re.search(r"\d", rest), rest)

    def test_salida_solo_lineas_permitidas(self):
        rc, text = _run(FakeApi(bodies={p: NONZERO for p in P.PRODUCTS}))
        for line in text.splitlines():
            self.assertTrue(line.startswith("[DB-OI-PROBE] "))
            P.safe_line(line)

    def test_safe_line_corta_una_cifra(self):
        for bad in ("OI 12345", "settle 1.2345", "oi=802", "EUU.OPT · 987 contratos"):
            with self.assertRaises(P.ProbeError):
                P.safe_line(bad)
        P.safe_line("[DB-OI-PROBE] EUU.OPT · OI 3-dic: cero")

    def test_ni_siquiera_una_fila_con_cantidad_en_la_salida(self):
        rc, text = _run(FakeApi(bodies={"EUU.OPT": NONZERO}))
        self.assertNotIn("quantity", text)
        self.assertNotIn("ts_ref", text)


class ClaveNuncaImpresa(unittest.TestCase):
    def test_clave_no_sale_en_ninguna_ruta(self):
        old = os.environ.get("DATABENTO_API_KEY")
        os.environ["DATABENTO_API_KEY"] = KEY
        try:
            for api in (FakeApi(), FakeApi(cost="9"), FakeApi(fail="metadata.get_cost"),
                        FakeApi(bodies={"EUU.OPT": NONZERO})):
                out, err = io.StringIO(), io.StringIO()
                old_out, old_err = sys.stdout, sys.stderr
                sys.stdout, sys.stderr = out, err
                try:
                    with mock.patch.object(P, "make_api", lambda key, _api=api: _api):
                        rc = P.main()
                finally:
                    sys.stdout, sys.stderr = old_out, old_err
                self.assertNotIn(KEY, out.getvalue() + err.getvalue())
                self.assertNotIn("SENTINELKEY", out.getvalue() + err.getvalue())
        finally:
            if old is None:
                os.environ.pop("DATABENTO_API_KEY", None)
            else:
                os.environ["DATABENTO_API_KEY"] = old

    def test_falta_la_clave_falla_sin_consultar(self):
        old = os.environ.pop("DATABENTO_API_KEY", None)
        try:
            err = io.StringIO()
            old_err = sys.stderr
            sys.stderr = err
            try:
                self.assertEqual(P.main(), 1)
            finally:
                sys.stderr = old_err
            self.assertIn("falta DATABENTO_API_KEY", err.getvalue())
        finally:
            if old is not None:
                os.environ["DATABENTO_API_KEY"] = old

    def test_excepcion_inesperada_solo_muestra_la_clase(self):
        os.environ["DATABENTO_API_KEY"] = KEY

        def boom(endpoint, params):
            raise RuntimeError("fallo con %s dentro" % KEY)
        err, out = io.StringIO(), io.StringIO()
        old_err, old_out = sys.stderr, sys.stdout
        sys.stderr, sys.stdout = err, out
        try:
            with mock.patch.object(P, "make_api", lambda key: boom):
                self.assertEqual(P.main(), 1)
        finally:
            sys.stderr, sys.stdout = old_err, old_out
            os.environ.pop("DATABENTO_API_KEY", None)
        self.assertIn("RuntimeError", err.getvalue())
        self.assertNotIn(KEY, err.getvalue() + out.getvalue())

    def test_la_clave_solo_va_como_auth_http(self):
        src = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("auth=auth", src)
        self.assertEqual(len(re.findall(r"DATABENTO_API_KEY", src.replace("falta DATABENTO_API_KEY", ""))), 2)
        self.assertNotRegex(src, r"print\([^)]*\bkey\b")
        self.assertNotRegex(src, r"f?[\"'][^\"']*\{key\}")


class SoloLectura(unittest.TestCase):
    def test_no_escribe_ficheros(self):
        with tempfile.TemporaryDirectory() as tmp:
            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                _run(FakeApi(bodies={p: NONZERO for p in P.PRODUCTS}))
                self.assertEqual(os.listdir(tmp), [])
            finally:
                os.chdir(cwd)

    def test_script_sin_escritura_ni_git(self):
        src = SCRIPT.read_text(encoding="utf-8")
        for needle in ("write_text", "write_bytes", ".mkdir(", "gzip", "archive_raw_response",
                       "subprocess", "git ", "open("):
            self.assertNotIn(needle, src, needle)

    def test_workflow_solo_dispatch_sin_schedule(self):
        import yaml
        doc = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
        on = doc.get("on", doc.get(True))
        self.assertEqual(list(on.keys()), ["workflow_dispatch"])
        self.assertNotIn("schedule", WORKFLOW.read_text(encoding="utf-8").replace("sin schedule", ""))
        self.assertEqual(doc["permissions"], {"contents": "read"})

    def test_workflow_sin_commits_artefactos_ni_volcados(self):
        import yaml
        text = WORKFLOW.read_text(encoding="utf-8")
        code = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))
        for needle in ("upload-artifact", "git commit", "git push", "git add", "set -x", "printenv",
                       "env |", "export ", "echo \"$DATABENTO", "echo ${{ secrets", "contents: write",
                       "[skip ci]"):
            self.assertNotIn(needle, code, needle)
        doc = yaml.safe_load(text)
        steps = doc["jobs"]["probe"]["steps"]
        with_secret = [s for s in steps if "DATABENTO_API_KEY" in str(s.get("env", {}))]
        self.assertEqual(len(with_secret), 1)
        self.assertEqual(with_secret[0]["env"]["DATABENTO_API_KEY"], "${{ secrets.DATABENTO_API_KEY }}")
        self.assertIn("databento_oi_probe.py", with_secret[0]["run"])
        self.assertEqual(code.count("secrets."), 1)
        self.assertNotIn("secrets.", str([s for s in steps if s is not with_secret[0]]))

    def test_workflow_llama_al_script_sin_argumentos_de_clave(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("run: python -u scripts/tools/databento_oi_probe.py\n", text)


class Acta(unittest.TestCase):
    def test_textos_literales(self):
        acta = (ROOT / "docs" / "actas" / "ACTA_T488U_DATABENTO_OI_PROBE.md").read_text(encoding="utf-8")
        self.assertIn("t489u · orden expresa de Sander 5-dic-2026: consulta única a Databento con tope < 5 USD.", acta)
        self.assertIn("t488u", acta)
        self.assertIn("nunca pagar nada más", acta)


if __name__ == "__main__":
    unittest.main()
