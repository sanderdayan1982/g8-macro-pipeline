"""t647u (OWNER 12-dic-2026): el semanal de metales avisa por Telegram cuando coint_error no está vacío."""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VPS = os.path.join(ROOT, "vps")
sys.path.insert(0, VPS)
import metals_vps as M  # noqa: E402


def _ws(metals):
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "data"))
    with open(os.path.join(d, "data", "MFV_G8_state.json"), "w", encoding="utf-8") as fh:
        json.dump({"generated": "x", "metals": metals}, fh)
    return d


class CointAlert(unittest.TestCase):
    def test_no_error_no_alert(self):
        d = _ws({"XAU": {"coint_error": ""}, "XAG": {"coint_ok": True}})
        self.assertEqual(M.coint_errors(d), [])
        sent = []
        self.assertIsNone(M.alert_coint(M.coint_errors(d), send=lambda t: sent.append(t) or (True, 1)))
        self.assertEqual(sent, [])

    def test_error_sends_once_and_redacts(self):
        d = _ws({"XAU": {"coint_error": "ImportError: No module named statsmodels SECRETO"}, "XAG": {"coint_error": ""}})
        errs = M.coint_errors(d)
        self.assertEqual([m for m, _ in errs], ["XAU"])
        sent = []
        ok, text = M.alert_coint(errs, secrets=("SECRETO",), send=lambda t: sent.append(t) or (True, 7))
        self.assertTrue(ok)
        self.assertEqual(len(sent), 1)
        self.assertIn("coint_error", sent[0])
        self.assertIn("XAU", sent[0])
        self.assertNotIn("SECRETO", sent[0])

    def test_missing_state_is_silent(self):
        self.assertEqual(M.coint_errors(tempfile.mkdtemp()), [])

    def test_uses_existing_channel(self):
        src = open(os.path.join(VPS, "metals_vps.py"), encoding="utf-8").read()
        self.assertIn("W.telegram", src)
        self.assertIn("alert_coint(coint_errors(workdir)", src)


if __name__ == "__main__":
    unittest.main()
