"""t491u + t492u (Sander, 5-dic-2026): la sesion cme_options 2026-12-03 queda marcada incompleta.

Sin red, sin clave, sin cifras CME. canonical/ sintetico y Databento simulado: cualquier
llamada de pago hace fallar el test. No toca ningun test existente.
"""
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "scripts", "tools"))

import build_options_summary as B  # noqa: E402
import cme_options_collector as C  # noqa: E402
import cme_session_exceptions_status as S  # noqa: E402

SESSION = "2026-12-03"
PRODUCTS = ["EUU", "JPU", "GBU", "6E", "6J", "6S"]
REASON = "OI no publicado por la fuente"
LABEL = "incompleta (OI no publicado por la fuente)"
ROOTS = [p.split(".")[0] for p in C.OPT_PARENTS + C.FUT_PARENTS]
HEADER = ",".join(C.CANON_HEADER)
# sabado 5-dic-2026 18:00 UTC -> sesion objetivo = viernes 4-dic; ultima en canonical = 2-dic
NOW = datetime(2026, 12, 5, 18, 0, tzinfo=timezone.utc)
COMMENT = ("# t491u · orden expresa de Sander 5-dic-2026: cme_options_collector.py se descongela solo para "
           "registrar la sesión 2026-12-03 como incompleta (OI no publicado por la fuente); umbral y cordura "
           "intactos. Hash ba50e4b3 → %s.")
HASH_LINES = [
    ("tests/test_c1_shadow.py", 17),
    ("tests/test_c2_options_shadow.py", 15),
    ("tests/test_exclusions.py", 23),
    ("tests/test_u1_dashboard_integration.py", 32),
    ("tests/test_u2_dictamen_fixes.py", 27),
]


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


class _FixedDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW if tz else NOW.replace(tzinfo=None)


def write_session(out, sess):
    d = Path(out) / sess
    d.mkdir(parents=True, exist_ok=True)
    for r in ROOTS:
        (d / f"{r}.csv").write_text(HEADER + "\r\n" + f"{sess},{r},X,SYM,2026-12-18,C,1,0,2,\r\n")


class FakeDatabento:
    def __init__(self, testcase):
        self.t, self.calls = testcase, []

    def __call__(self, auth, endpoint, params):
        self.calls.append((endpoint, params.get("start")))
        self.t.fail("llamada a Databento: %s %s" % (endpoint, params.get("start")))


class ExceptionsFile(unittest.TestCase):
    def setUp(self):
        self.doc = json.loads(_read("sources/cme_options_session_exceptions.json"))

    def test_registers_exactly_the_session_with_six_products_reason_run_and_order(self):
        self.assertEqual(len(self.doc["sessions"]), 1)
        item = self.doc["sessions"][0]
        self.assertEqual(item["session"], SESSION)
        self.assertEqual(item["products"], PRODUCTS)
        self.assertEqual(item["reason"], REASON)
        self.assertIn("47555658791", item["evidence"])
        self.assertEqual(item["order"], "t491u")

    def test_no_market_figures_secrets_or_ip(self):
        text = _read("sources/cme_options_session_exceptions.json")
        # solo fecha, id de run y t491u llevan digitos
        stripped = re.sub(r"G8_CME_OPTIONS_SESSION_EXCEPTIONS/1|2026-12-03|47555658791|t491u|6E|6J|6S", "", text)
        self.assertEqual(re.findall(r"\d", stripped), [])
        self.assertNotRegex(text, r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
        for word in ("key", "secret", "token", "password"):
            self.assertNotIn(word, text.lower().replace("schema", ""))

    def test_no_forbidden_json_keys_for_public_tree(self):
        forbidden = {"walls", "front_oi", "front_metrics", "pin_k", "call_k", "put_k", "pin", "strikes_c",
                     "strikes_p", "call", "put", "oi", "top", "iv30_atm", "rr25", "F1"}
        for rel in ("sources/cme_options_session_exceptions.json", "data/public/options_incomplete_sessions.json"):
            found = set()

            def walk(o):
                if isinstance(o, dict):
                    for k, v in o.items():
                        found.add(k)
                        walk(v)
                elif isinstance(o, list):
                    for v in o:
                        walk(v)
            walk(json.loads(_read(rel)))
            self.assertEqual(sorted(found & forbidden), [], rel)

    def test_reason_lookup(self):
        self.assertEqual(C.excepted_session_reason(SESSION), REASON)
        self.assertEqual(C.excepted_session_reason(date(2026, 12, 3)), REASON)
        self.assertIsNone(C.excepted_session_reason("2026-12-02"))
        self.assertIsNone(C.excepted_session_reason("2026-12-04"))

    def test_missing_or_broken_file_means_no_exceptions(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(C.excepted_session_reason(SESSION, Path(tmp) / "nope.json"))
            bad = Path(tmp) / "bad.json"
            bad.write_text("{no json")
            self.assertIsNone(C.excepted_session_reason(SESSION, bad))
            weird = Path(tmp) / "weird.json"
            weird.write_text("[1, 2]")
            self.assertIsNone(C.excepted_session_reason(SESSION, weird))


class CollectorSkipsRegisteredSession(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / "canonical"
        self.out.mkdir()
        write_session(self.out, "2026-12-02")
        self.state = Path(self.tmp.name) / "state.json"
        self.db = FakeDatabento(self)
        self.processed = []
        self.patches = [
            mock.patch.object(C, "OUT_DIR", self.out),
            mock.patch.object(C, "STATE_FILE", self.state),
            mock.patch.object(C, "datetime", _FixedDatetime),
            mock.patch.object(C, "get_api_key", lambda: "k"),
            mock.patch.object(C, "api_get", self.db),
            mock.patch.object(C, "notify", lambda m: None),
            mock.patch.object(sys, "argv", ["cme_options_collector.py"]),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def run_main(self, exceptions_path=None):
        def proc(auth, sess):
            self.processed.append(str(sess))
            write_session(self.out, str(sess))
            return True
        buf = io.StringIO()
        real = C.excepted_session_reason
        with mock.patch.object(C, "process_session", proc), redirect_stdout(buf), \
                mock.patch.object(C, "excepted_session_reason", lambda s: real(s, exceptions_path)):
            C.main()
        return buf.getvalue()

    def test_pending_without_exception_would_include_the_blocked_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp) / "none.json"
            empty.write_text(json.dumps({"sessions": []}))
            self.run_main(empty)
        self.assertEqual(self.processed, [SESSION, "2026-12-04"])

    def test_registered_session_is_skipped_with_warning_and_next_one_runs(self):
        out = self.run_main()
        self.assertEqual(self.processed, ["2026-12-04"])  # el 3-dic no se procesa: no bloquea
        self.assertIn("2026-12-03 incompleta (OI no publicado por la fuente)", out)
        self.assertIn("se salta", out)

    def test_nothing_is_downloaded_or_written_for_the_registered_session(self):
        self.run_main()
        self.assertEqual(self.db.calls, [])
        self.assertFalse((self.out / SESSION).exists())  # ni ceros ni copia de otro dia
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["2026-12-02", "2026-12-04"])

    def test_registered_session_never_reaches_canonical_or_calculations(self):
        self.run_main()
        present = C.present_sessions(self.out)
        self.assertNotIn(SESSION, [str(s) for s in present])
        names = sorted(p.name for p in self.out.iterdir() if p.is_dir())
        self.assertNotIn(SESSION, names)
        # el resumen del panel se construye solo con los dias que hay en canonical
        with mock.patch.object(B, "CANONICAL", self.out):
            sessions = sorted(p.name for p in B.CANONICAL.iterdir() if p.is_dir())
        self.assertEqual(sessions, ["2026-12-02", "2026-12-04"])

    def test_skipped_session_does_not_advance_state_as_success_for_it(self):
        self.run_main()
        if self.state.exists():
            self.assertNotEqual(json.loads(self.state.read_text()).get("last_success"), SESSION)

    def test_all_pending_registered_is_a_clean_noop(self):
        # solo el 3-dic pendiente (hoy = 4-dic por la tarde): no falla, no descarga
        write_session(self.out, "2026-12-02")
        fixed = datetime(2026, 12, 4, 18, 0, tzinfo=timezone.utc)

        class D(datetime):
            @classmethod
            def now(cls, tz=None):
                return fixed if tz else fixed.replace(tzinfo=None)
        with mock.patch.object(C, "datetime", D):
            out = self.run_main()
        self.assertEqual(self.processed, [])
        self.assertIn("incompleta", out)
        self.assertEqual(self.db.calls, [])


class ThresholdAndSanityUntouched(unittest.TestCase):
    def test_floors_unchanged(self):
        self.assertEqual((C.MIN_OPT_SETTLES, C.MIN_OPT_OI_ROWS, C.MIN_FUT_SETTLES), (200, 50, 5))

    def test_sanity_check_still_present_and_does_not_consult_the_registry(self):
        src = _read("scripts/cme_options_collector.py")
        self.assertIn("n_oi < MIN_OPT_OI_ROWS", src)
        self.assertIn("len(recs) < MIN_FUT_SETTLES", src)
        body = src[src.index("def process_session"):src.index("def main")]
        self.assertNotIn("excepted_session_reason", body)
        self.assertNotIn("EXCEPTIONS_FILE", body)
        # el registro solo se consulta en el bucle de pendientes de main()
        self.assertEqual(src.count("excepted_session_reason("), 2)  # definicion + un uso

    def test_exception_only_skips_registered_dates(self):
        self.assertIsNone(C.excepted_session_reason("2026-12-04"))
        self.assertIsNone(C.excepted_session_reason("2026-12-07"))


class NewStatusFile(unittest.TestCase):
    def test_status_file_matches_exceptions_file(self):
        self.assertEqual(_read("data/public/options_incomplete_sessions.json"), S.render(S.build()))

    def test_check_mode_is_green(self):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "tools", "cme_session_exceptions_status.py"),
                            "--check"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_status_shows_incomplete_session_with_literal_label(self):
        doc = json.loads(_read("data/public/options_incomplete_sessions.json"))
        self.assertEqual(doc["incomplete_sessions"], 1)
        item = doc["sessions"][0]
        self.assertEqual(item["session"], SESSION)
        self.assertEqual(item["status"], "incompleta")
        self.assertEqual(item["label"], LABEL)
        self.assertEqual(item["products"], PRODUCTS)

    def test_new_file_is_not_one_of_the_frozen_or_private_status_files(self):
        self.assertFalse(S.STATUS.name.startswith("CME_"))
        self.assertNotEqual(S.STATUS.name, "OPTIONS_SURFACE.json")
        code = _read("scripts/tools/cme_session_exceptions_status.py")
        self.assertNotIn("import cme_run_status", code)
        self.assertNotIn("from cme_run_status", code)

    def test_drift_is_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "exc.json"
            p.write_text(json.dumps({"sessions": []}))
            self.assertEqual(S.build(p)["incomplete_sessions"], 0)
            self.assertNotEqual(S.render(S.build(p)), _read("data/public/options_incomplete_sessions.json"))


class PanelWarning(unittest.TestCase):
    def setUp(self):
        self.html = _read("docs/index.html")

    def test_panel_has_slot_and_reads_the_new_status_file(self):
        self.assertEqual(self.html.count('id="opt-incomplete"'), 1)
        self.assertIn("options_incomplete_sessions.json", self.html)
        self.assertIn("t491u", self.html)

    def test_slot_is_inside_section_06_before_the_surface(self):
        sec = self.html[self.html.index('id="section-options"'):]
        self.assertLess(sec.index('id="opt-incomplete"'), sec.index('id="opt-surface"'))

    def test_warning_text_comes_from_status_and_never_invents_values(self):
        i = self.html.index("t491u — aviso")
        block = self.html[i:self.html.index("</script>", i)]
        self.assertIn("x.label", block)
        self.assertIn("neither zero nor a copy of another day", block)  # LOTE3 · orden expresa de Sander 24-dic-2026 («SI PASALO A INGLES TODO»)
        self.assertNotIn("innerHTML = html + ", block)
        self.assertIn("escInc(", block)  # escapado

    def test_warning_script_is_valid_javascript(self):
        i = self.html.index("t491u — aviso")
        start = self.html.rindex("<script>", 0, i) + len("<script>")
        js = self.html[start:self.html.index("</script>", i)]
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "inc.js"
            f.write_text(js, encoding="utf-8")
            try:
                r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
            except FileNotFoundError:
                self.skipTest("node no disponible")
        self.assertEqual(r.returncode, 0, r.stderr)


class FrozenHashesFollowOrder(unittest.TestCase):
    def test_new_hash_is_the_real_collector_hash(self):
        full = hashlib.sha256(open(os.path.join(ROOT, "scripts", "cme_options_collector.py"), "rb").read()).hexdigest()
        self.assertEqual(len(full), 64)
        for rel, line_no in HASH_LINES:
            text = _read(rel)
            lines = text.split("\n")
            self.assertNotIn("ba50e4b30dde2f3c", text, rel)
            joined = "\n".join(lines[line_no - 2:line_no + 1])  # test_exclusions lleva el literal en la linea de arriba
            self.assertIn(full, joined, rel)
            self.assertIn(COMMENT % full[:8], joined, rel)


class ActaLiteral(unittest.TestCase):
    def setUp(self):
        self.acta = _read("docs/actas/ACTA_T491U_SESION_INCOMPLETA.md")
        self.full = hashlib.sha256(open(os.path.join(ROOT, "scripts", "cme_options_collector.py"), "rb").read()).hexdigest()

    def test_t491u_literal(self):
        self.assertIn("«t491u · orden expresa de Sander 5-dic-2026: sesión cme_options 2026-12-03 marcada "
                      "incompleta (OI no publicado por la fuente); sin datos inventados; umbral intacto.»", self.acta)

    def test_t492u_literal_with_real_hash(self):
        self.assertIn("«" + COMMENT % self.full[:8] + "»", self.acta)

    def test_acta_lists_the_five_lines(self):
        for rel, n in HASH_LINES:
            self.assertIn("%s:%d" % (rel, n), self.acta)

    def test_acta_has_no_figures_secrets_or_ip(self):
        self.assertNotRegex(self.acta, r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
        self.assertNotIn("DATABENTO_API_KEY=", self.acta)


if __name__ == "__main__":
    unittest.main()
