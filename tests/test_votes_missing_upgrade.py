"""A Gmail-failure placeholder can be replaced when the mail is later fetched.

FRESH history stays byte-identical. Duplicate keys are not appended.
"""
import csv
import io
import os
import shutil
import sys
import tempfile
import unittest
from datetime import date

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "scripts", "tools"))
import votes_ingest as V  # noqa: E402
import votes_csv_merge as M  # noqa: E402

SESSION = date(2026, 12, 17)


def _row(**fields):
    row = {col: "" for col in V.COLUMNS}
    row.update(fields)
    return row


def _write(path, rows):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=V.COLUMNS, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({col: row.get(col, "") for col in V.COLUMNS})
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(buf.getvalue())


class PlaceholderUpgrade(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.path = os.path.join(self.tmp, "votes.csv")

    def test_missing_row_is_replaced_when_fresh_mail_arrives(self):
        missing = _row(
            fecha_cierre="2026-12-17", script="RISK_G8", version="1.2.4",
            ccy="G8", estado="MISSING", voto="NA", stale="false",
            family="RISK", parts_expected="1", parts_received="0",
            rule_version="3", session_type="REGULAR",
        )
        fresh_hist = _row(
            fecha_cierre="2026-12-16", script="RISK_G8", version="1.2.4",
            ccy="G8", estado="RISK-OFF", voto="NA", stale="false",
            snapshot_id="RISK_G8:1", hora_recepcion_utc="2026-12-16T22:00:09Z",
            id_correo="ee9a6480a9f38c08", family="RISK",
            parts_expected="1", parts_received="1", rule_version="3",
            session_type="REGULAR",
        )
        _write(self.path, [fresh_hist, missing])
        with open(self.path, "rb") as fh:
            before = fh.read()
        incoming = dict(missing, estado="RISK-OFF", snapshot_id="RISK_G8:2",
                        hora_recepcion_utc="2026-12-17T22:00:09Z",
                        id_correo="abcdabcdabcdabcd", parts_received="1")
        n = V.append_rows(self.path, [incoming, dict(fresh_hist, estado="CHANGED")])
        self.assertEqual(n, 1)
        with open(self.path, "rb") as fh:
            after = fh.read()
        self.assertTrue(after.startswith(before.split(b"2026-12-17")[0]))
        with open(self.path, encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["estado"], "RISK-OFF")
        self.assertEqual(rows[0]["fecha_cierre"], "2026-12-16")
        self.assertEqual(rows[1]["estado"], "RISK-OFF")
        self.assertEqual(rows[1]["id_correo"], "abcdabcdabcdabcd")
        self.assertEqual(V.append_rows(self.path, [incoming]), 0)

    def test_gmail_failure_stale_without_mail_id_is_replaced(self):
        stale = _row(
            fecha_cierre="2026-12-17", script="RTF10_G8", version="3.10.0",
            ccy="USD", estado="STALE", voto="NA", stale="true",
            family="RTF10", parts_expected="5", parts_received="0",
            rule_version="3", session_type="REGULAR",
        )
        _write(self.path, [stale])
        incoming = dict(stale, estado="OK", stale="false",
                        hora_recepcion_utc="2026-12-17T22:00:05Z",
                        id_correo="6b797a005cb617a1", parts_received="5")
        self.assertEqual(V.append_rows(self.path, [incoming]), 1)
        with open(self.path, encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(rows[0]["estado"], "OK")
        self.assertEqual(rows[0]["id_correo"], "6b797a005cb617a1")

    def test_fresh_row_is_not_rewritten(self):
        fresh = _row(
            fecha_cierre="2026-12-16", script="E21", version="1.0.1",
            ccy="EUR", estado="FRESH", voto="+1", stale="false",
            family="R", rule_version="3", session_type="REGULAR",
        )
        _write(self.path, [fresh])
        with open(self.path, "rb") as fh:
            before = fh.read()
        changed = dict(fresh, voto="-1", estado="FRESH")
        self.assertEqual(V.append_rows(self.path, [changed]), 0)
        with open(self.path, "rb") as fh:
            self.assertEqual(fh.read(), before)

    def test_merge_replaces_missing_and_keeps_fresh(self):
        header = "fecha_cierre,script,ccy,estado,id_correo,hora_recepcion_utc\n"
        main = (
            header
            + "2026-12-16,E21,EUR,FRESH,,\n"
            + "2026-12-17,RISK_G8,G8,MISSING,,\n"
        ).encode()
        other = (
            header
            + "2026-12-16,E21,EUR,CHANGED,,\n"
            + "2026-12-17,RISK_G8,G8,RISK-OFF,abcdabcdabcdabcd,2026-12-17T22:00:09Z\n"
        ).encode()
        merged = M.merge_votes_bytes(main, other).decode()
        self.assertIn("2026-12-16,E21,EUR,FRESH,,", merged)
        self.assertNotIn("CHANGED", merged)
        self.assertIn("2026-12-17,RISK_G8,G8,RISK-OFF,abcdabcdabcdabcd,2026-12-17T22:00:09Z", merged)
        self.assertNotIn("MISSING", merged)


if __name__ == "__main__":
    unittest.main()
