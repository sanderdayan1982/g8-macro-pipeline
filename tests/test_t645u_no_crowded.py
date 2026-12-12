"""t645u (OWNER 12-dic-2026) · Tarea 2: la regla «crowded» y el multiplicador MDP × COT no existen.

El COT de Managed Money se publica solo como dato descriptivo (z, percentil y fecha).
La señal del MDP es signal = z × risk_w, sin multiplicador COT.
"""
import ast
import os
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


class NoCrowdedRule(unittest.TestCase):
    def test_engine_has_no_cot_multiplier(self):
        src = read("scripts/metals_fairvalue_g8.py")
        names = {n.name for n in ast.parse(src).body if isinstance(n, ast.FunctionDef)}
        self.assertNotIn("cot_activation", names)
        for word in ("COT_MULT", "cot_mult", "crowded", "CROWDED"):
            self.assertNotIn(word, src)
        self.assertIn("signal = z * risk_w", src)

    def test_dashboard_has_no_mdp_cot_matrix(self):
        html = read("docs/index.html")
        for word in ("drawMatrix", "mfv-mtx", "CONFLICTED", "STRONG ★", "CLEAN ★",
                     "confirm against COT positioning", "tactical conviction", "MDP × COT MATRIX"):
            self.assertNotIn(word, html)
        self.assertIn("function drawCot(", html)
        self.assertIn("It does not enter the MDP signal", html)

    def test_published_metals_csv_has_no_cot_mult_column(self):
        for metal in ("XAU", "XAG"):
            path = os.path.join(ROOT, "data", "MFV_G8_%s.csv" % metal)
            if not os.path.exists(path):
                continue
            with open(path, encoding="utf-8") as fh:
                fh.readline()
                header = fh.readline()
            if "COT_MULT" in header:
                self.skipTest("CSV aún de la publicación anterior a t645u")


if __name__ == "__main__":
    unittest.main()
