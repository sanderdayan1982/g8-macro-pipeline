"""Lote 3 · orden expresa de Sander 24-dic-2026 («SI PASALO A INGLES TODO»).

El texto de la página va en inglés. Las frases que los motores escriben en español dentro de los JSON se
traducen SOLO en pantalla (G8EN): motores, ficheros de datos, Telegram y señales no cambian.
"""
import json
import os
import re
import subprocess
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SPANISH = re.compile(r"[áéíóúñ¿¡]|\b(sin|para|que|hasta|desde|fuente|falta|libro|divisa|extremo|suelo|techo|dato|días|del|los|las|cesta)\b", re.I)


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


def _translate(items):
    m = re.search(r"window\.G8EN = \(function.*?\}\)\(\);", _read("docs/index.html"), re.S)
    prog = "var window = {};\n" + m.group(0) + "\nprocess.stdout.write(JSON.stringify(" + json.dumps(items) + ".map(window.G8EN)));"
    return json.loads(subprocess.check_output(["node", "-e", prog], text=True))


class Translator(unittest.TestCase):
    def test_numbers_and_currencies_survive_the_translation(self):
        src = ["EUR−USD -177 bp (z suelo) · GBP−USD +5 bp (z techo)",
               "CTF ON: ninguna · ΔTP22 USD -5 EUR -1 JPY -25 · sin evaluar: GBP(NO_DATA)",
               "f USD 21 s. +2.09 % (z +0.99) · dispersión COMUN p57.5 · S 64 %",
               "NOM/REAL/BE EST 23-12 ±6 pb (curva F2 RBA 16-12; vs USD y alertas con RBA)",
               "Fuera del presupuesto del registro (4.0 días hábiles GB|BOE_CURVE_PAUSE)",
               "8 rendimientos válidos del contrato 6EH7 (<21)",
               "8 rendimientos válidos del contrato 6EH7 (<21); día de cambio de contrato excluido",
               "sin historia de settlements", "sin contrato", "sin opciones CME",
               "La BoE publica su curva hasta 2026-12-17 sin el punto 0.5Y desde 2026-12-07 (9 días hábiles): no falta ninguna observación exigible. NO es dato nuevo: último dato oficial 2026-12-04, sin imputar. Regla oficial: https://x",
               "Hereda el hueco de GBP_BILL_6M (la BoE no publica el 0.5Y desde 2026-12-07): última salida con las 5 entradas = 2026-12-04; el modelo no añade filas sin el 0.5Y. NO es dato nuevo completo. Regla oficial: https://x"]
        out = _translate(src)
        for a, b in zip(src, out):
            self.assertIsNone(SPANISH.search(b), b)
            self.assertEqual(sorted(re.findall(r"[+−±-]?\d[\d.]*", a)), sorted(re.findall(r"[+−±-]?\d[\d.]*", b)), b)
            self.assertEqual(re.findall(r"\b(?:USD|EUR|GBP|JPY)\b", a), re.findall(r"\b(?:USD|EUR|GBP|JPY)\b", b))

    def test_unknown_text_codes_and_empty_values_pass_through(self):
        src = ["AMPLE", "NO_DATA", "USD", "some new sentence 1.23", "", None, 4.2]
        self.assertEqual(_translate(src), src)


class PageText(unittest.TestCase):
    def test_fixed_labels_are_english(self):
        html = _read("docs/index.html")
        self.assertIn('<html lang="en">', html)
        for old in ("LECTURA DE 8 SEGUNDOS", "TIPOS OFICIALES G8", ">sin feed<", ">atrasado ", ">Próxima reunión<", "Cargando brief",
                    "LIBRO PRIVADO", "Régimen</th>", "metodología'", "BRIEF ATRASADO", "DATOS CONGELADOS", ">teclas 0"):
            self.assertNotIn(old, html)
        for f in ("health.js", "charts.js", "data-loader.js"):
            code = re.sub(r"/\*.*?\*/|//[^\n]*", "", _read("docs/js/" + f), flags=re.S)
            self.assertIsNone(re.search(r"['\"`][^'\"`\n]*[áéíóúñ][^'\"`\n]*['\"`]", code), f)

    def test_volatility_table_scrolls_and_metal_labels_do_not_contradict(self):
        html = _read("docs/index.html")
        i = html.index("<th>Pair</th><th>Gate 0</th>")
        self.assertIn('<div class="attr-wrap"><table class="attr-table fxvol-table">', html[i - 200:i])
        self.assertNotIn("RICH vs fair", html)
        self.assertIn("daily scale, not comparable with the weekly Z", html)

    def test_argos_reader_accepts_both_languages(self):
        src = _read("scripts/argos_rates.py")
        for word in ("sin feed", "no feed", "sin historia", "no history", "sin ACM", "no ACM", "SIN DATO", "NO DATA"):
            self.assertIn('"%s"' % word, src)
        self.assertIn("global.G8EN = function (x) { return x; };", _read("scripts/argos_render.js"))


class IssueCounter(unittest.TestCase):
    """Un dato en su fecha con el último intento fallido es RETRY; todo lo demás se revisa. Nada desaparece."""

    def _split(self, issues):
        src = _read("docs/js/health.js")
        body = src[src.index("var ON_TIME"):src.index("function tr(x)")]
        return json.loads(subprocess.check_output(["node", "-e", body + "\nvar g = split(" + json.dumps(issues) +
                          "); process.stdout.write(JSON.stringify({a: g.attention.map(x => x.file), r: g.retry.map(x => x.file)}));"], text=True))

    def test_split(self):
        def row(f, state, have, exp, flags):
            return {"file": f, "state": state, "have_max": have, "expected_obs": exp, "flags": flags}
        out = self._split([
            row("ontime", "CURRENT", "2026-12-22", "2026-12-22", ["LAST_FETCH_FAILED"]),
            row("late_date", "CURRENT", "2026-12-21", "2026-12-22", ["LAST_FETCH_FAILED"]),
            row("late_state", "STALE", "2026-12-04", "2026-12-04", ["LAST_FETCH_FAILED"]),
            row("overdue", "OVERDUE", "2026-12-22", "2026-12-22", ["LAST_FETCH_FAILED"]),
            row("no_attempt_flag", "CURRENT", "2026-12-22", "2026-12-22", []),
            row("other_flag", "CURRENT", "2026-12-22", "2026-12-22", ["LAST_FETCH_FAILED", "VPS_UNITS"]),
        ])
        self.assertEqual(out["r"], ["ontime"])
        self.assertEqual(out["a"], ["late_date", "late_state", "overdue", "no_attempt_flag", "other_flag"])


if __name__ == "__main__":
    unittest.main()
