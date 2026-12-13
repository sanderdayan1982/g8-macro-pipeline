"""t657u (OWNER 13-dic-2026): el aviso de decisión no reflejada compara también con policy_evidence.json.

Caso real de la semana: RBNZ sube la OCR a 3,00 % efectiva el 10-12-2026, la serie oficial sigue a 2,75 tres días
hábiles NZ (10, 11 y 14-dic) y policy_decisions.csv no tiene la fila. El aviso tiene que saltar.
No modifica tests existentes.
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from g8common import cb_direct as CBD  # noqa: E402
from g8common import schedule as SC  # noqa: E402

EVIDENCE = {"policies": {"NZD_OCR.csv": {
    "rate": 3.0, "effective_on_or_before": "2026-12-10", "verified_at": "2026-12-12T21:02:00Z",
    "source": "https://www.rbnz.govt.nz/en/news-and-events/news/2026/12/ocr-increased-by-25-basis-points-to-3-percent"}}}
OFFICIAL_275_THREE_DAYS = [("20261208", 2.75), ("20261209", 2.75),
                           ("20261210", 2.75), ("20261211", 2.75), ("20261214", 2.75)]


class AlertWithEvidence(unittest.TestCase):
    def setUp(self):
        self.cals = SC.load_calendars(ROOT)
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        os.makedirs(os.path.join(self.td.name, "sources"))
        Path(self.td.name, "sources", "policy_evidence.json").write_text(json.dumps(EVIDENCE), encoding="utf-8")

    def test_evidence_is_read_as_a_verified_decision(self):
        d = CBD.evidence_decisions(self.td.name)
        self.assertEqual([(x["effective"], x["rate"]) for x in d], [(date(2026, 12, 10), 3.0)])

    def test_real_case_alerts_without_policy_decisions_row(self):
        import fetch_bis_ocr as F
        os.environ["G8_NO_SEND"] = "1"
        texts = F.alert_unreflected(self.td.name, OFFICIAL_275_THREE_DAYS, [], date(2026, 12, 15), self.cals)
        self.assertEqual(len(texts), 1)
        self.assertIn("20261210", texts[0])
        self.assertIn("3.00%", texts[0])

    def test_no_alert_once_official_series_reflects_it(self):
        import fetch_bis_ocr as F
        os.environ["G8_NO_SEND"] = "1"
        rows = OFFICIAL_275_THREE_DAYS[:2] + [("20261210", 3.0), ("20261211", 3.0)]
        self.assertEqual(F.alert_unreflected(self.td.name, rows, [], date(2026, 12, 15), self.cals), [])

    def test_same_decision_in_both_sources_alerts_once(self):
        dec = [{"country": "NZ", "effective": date(2026, 12, 10), "rate": 3.0, "source": "x"}]
        self.assertEqual(len(CBD.all_verified_decisions(self.td.name, dec)), 1)

    def test_repo_evidence_file_carries_the_nz_decision(self):
        d = CBD.evidence_decisions(ROOT)
        self.assertTrue(any(x["effective"] == date(2026, 12, 10) and x["rate"] == 3.0 for x in d))


if __name__ == "__main__":
    unittest.main()
