"""Telegram, brief.json y página dicen lo mismo (24-dic-2026, v2.9.1). Orden de Sander: «TODO EL SISTEMA DEBE ESTAR ALINEADO». Sin red."""
import copy
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import dashboard_alerts as DA  # noqa: E402

PAGE = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
BAD = {"mdp_z": 0.983, "regime": "REVERSION", "regime_valid": False, "coint_ok": False, "quality": "REVIEW"}


def cut(a, b):
    i = PAGE.index(a)
    return PAGE[i:PAGE.index(b, i)]


def node(js):
    r = subprocess.run(["node", "-e", "const window={};" + js], capture_output=True, text=True, timeout=30)
    if r.returncode:
        raise AssertionError(r.stderr)
    return r.stdout


class Phrases(unittest.TestCase):
    def test_invalid_regime_is_said_first(self):
        t = DA.metal_phrase("XAU", BAD)
        self.assertEqual(t, "XAU RÉGIMEN NO VÁLIDO (sin cointegración) · z +0.98 solo para análisis")
        self.assertNotIn("REVERSION", t)

    def test_other_cause_is_not_called_cointegration(self):
        self.assertNotIn("cointegración", DA.metal_phrase("XAU", dict(BAD, coint_ok=True)))

    def test_valid_or_unknown_regime_keeps_the_old_text(self):
        for v in (True, None):
            self.assertEqual(DA.metal_phrase("XAG", dict(BAD, regime_valid=v)), "XAG z +0.98 REVERSION")

    def test_dispersion(self):
        d = {"band": "COMUN", "D_pct": 87.3, "candidate": {"band": "DISPERSO", "sessions": 1, "needed": 3}}
        self.assertEqual(DA.dispersion_phrase(d), "COMUN confirmada, candidata DISPERSO 1/3 (p87.3)")
        self.assertEqual(DA.dispersion_phrase({"band": "MIXTO", "D_pct": 50.0}), "MIXTO p50.0")


class Alerts(unittest.TestCase):
    def run_metals(self, cur, prev):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        Path(tmp, "MFV_G8_state.json").write_text(json.dumps({"metals": {"XAU": cur}}), encoding="utf-8")
        st, lines = {"metals": {"XAU": prev}}, []
        with patch.object(DA, "DATA", tmp):
            DA.check_metals(st, lines)
        return st["metals"]["XAU"], lines

    def test_the_new_fields_do_not_fire_an_alert(self):
        prev = {"regime": "REVERSION", "zband": "", "mband": "", "quality": "REVIEW"}
        s, lines = self.run_metals(BAD, prev)
        self.assertEqual(lines, [])
        self.assertIs(s["regime_valid"], False)

    def test_an_alert_carries_the_warning(self):
        prev = {"regime": "MOMENTUM", "zband": "", "mband": "", "quality": "REVIEW"}
        _, lines = self.run_metals(BAD, prev)
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("§04 XAU RÉGIMEN NO VÁLIDO"))
        self.assertIn("régimen MOMENTUM → REVERSION", lines[0])

    def test_first_message_of_telegram(self):
        out = "\n".join(DA.summary_baseline({"metals": {"XAU": dict(BAD, z=0.983)}}))
        self.assertIn("XAU RÉGIMEN NO VÁLIDO (sin cointegración) · z +0.98 solo para análisis  · quality REVIEW", out)


class SameTextOnThePage(unittest.TestCase):
    def test_page_shows_the_engine_text_in_english(self):
        new = DA.metal_phrase("XAU", BAD) + " [REVIEW] — valoración, no timing"
        fac = "f USD 21 s. +1.84 % (z +0.84) · dispersión " + DA.dispersion_phrase(
            {"band": "COMUN", "D_pct": 87.3, "candidate": {"band": "DISPERSO", "sessions": 1, "needed": 3}}) + " · S 64 %"
        i = PAGE.index("window.G8EN = (function () {")
        en = PAGE[i:PAGE.index("}());", i) + 5] if "}());" in PAGE[i:i + 40000] else PAGE[i:PAGE.index("})();", i) + 5]
        out = json.loads(node(en + cut("var _metals = null;", "function render(b) {") +
                              "_metals={XAU:{regime_valid:false}};console.log(JSON.stringify([metalsText({sec:'§04/§05 Metales MDP'},window.G8EN(%s)),factorText(window.G8EN(%s))]))"
                              % (json.dumps(new), json.dumps(fac))))
        self.assertEqual(out[0], "XAU REGIME NOT VALID (no cointegration) · z +0.98 for analysis only [REVIEW] — valuation, not timing")
        self.assertEqual(out[1], "f USD 21 sessions +1.84 % (z +0.84) · dispersion COMMON confirmed, candidate DISPERSED 1/3 (p87.3) · S 64 %")


if __name__ == "__main__":
    unittest.main()
