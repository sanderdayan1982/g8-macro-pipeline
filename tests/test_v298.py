"""v2.9.8: the Brief no longer repeats the positioning that 0-POS-G8 already shows (order of Sander, 25-dic-2026)."""
import json
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "docs/index.html").read_text(encoding="utf-8")


class BriefWithoutCot(unittest.TestCase):
    def test_no_column_date_chip_or_check(self):
        for gone in ("<th>LF z</th>", "<th>COT</th>", "COT <b>", "twin POS", "r.cot_state", "r.lf_z", "a.cot"):
            self.assertNotIn(gone, HTML)

    def test_header_and_row_have_the_same_cells(self):
        head = re.search(r"<table class=\"book\"><thead><tr>(.*?)</tr>", HTML).group(1)
        row = HTML[HTML.index("h += '<tr data-ccy=\"'"):]
        row = row[:row.index("</tr>';")]
        self.assertEqual(head.count("<th"), 11)
        self.assertEqual(row.count("<td"), 11)

    def test_filter_keeps_everything_that_is_not_cot(self):
        fn = re.search(r"function notCot\(t\) \{.*?\}\n", HTML).group(0)
        b = json.loads((ROOT / "data/alerts/brief.json").read_text(encoding="utf-8"))
        texts = [x["sec"] for x in b["bullets"]] + [f for r in b["book"] for f in r.get("flags") or []]
        out = subprocess.check_output(["node", "-e", fn + "console.log(JSON.stringify(%s.map(notCot)))" % json.dumps(texts)], text=True)
        for t, keep in zip(texts, json.loads(out)):
            self.assertEqual(keep, not re.match(r"(§09 )?COT\b", t), t)

    def test_the_data_stays_for_the_rest_of_the_system(self):
        self.assertIn("function drawCot(", HTML)
        self.assertIn("cot", json.loads((ROOT / "data/alerts/brief.json").read_text(encoding="utf-8"))["as_of"])


if __name__ == "__main__":
    unittest.main()
