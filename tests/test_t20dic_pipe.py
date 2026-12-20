"""T20DIC-PIPE (20-dic-2026): antigüedad visible del POS twin-test en §00 (solo presentación)."""
import os
import unittest

HTML = os.path.join(os.path.dirname(__file__), "..", "docs", "index.html")


class TwinAge(unittest.TestCase):
    def test_brief_gate_shows_window_age_and_amber_when_stale(self):
        html = open(HTML, encoding="utf-8").read()
        self.assertIn("TWIN_STALE_DAYS = 30", html)
        self.assertIn("' · ventana ' + g.pos_twin.from + '→' + g.pos_twin.to", html)
        self.assertIn("st === 'PASSED' ? (twStale ? 'g-warn' : '')", html)


if __name__ == "__main__":
    unittest.main()
