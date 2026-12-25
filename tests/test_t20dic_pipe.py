"""T20DIC-PIPE (20-dic-2026): antigüedad visible del POS twin-test en §00 (solo presentación)."""
import os
import unittest

HTML = os.path.join(os.path.dirname(__file__), "..", "docs", "index.html")


class TwinAge(unittest.TestCase):
    def test_the_pos_check_left_the_page(self):
        html = open(HTML, encoding="utf-8").read()
        # Orden expresa de Sander, 25-dic-2026: «Sí, quítalo» (el COT del Brief y el aviso «POS check against TradingView», ya están en POS-G8).
        # Antes este caso exigía el aviso con su antigüedad; ahora exige que no esté en la página.
        self.assertNotIn("pos_twin", html)
        self.assertNotIn("POS check against TradingView", html)


if __name__ == "__main__":
    unittest.main()
