"""Evidencia externa BoC Valet para CAD_NOM_2Y: consulta registrada, sin ffill ni escritura del CSV."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

from g8common import freshness as FR  # noqa: E402
from g8common import ingest as ING  # noqa: E402
from g8fakes import Clock  # noqa: E402
import probe_boc_valet_evidence as P  # noqa: E402

VALET_CSV = '''"TERMS AND CONDITIONS"
"https://www.bankofcanada.ca/terms/"

"SERIES"
"id","label"
"BD.CDN.2YR.DQ.YLD","Benchmark bond yield, 2-year"

"OBSERVATIONS"
"date","BD.CDN.2YR.DQ.YLD"
"2026-12-15","3.13"
"2026-12-16","3.13"
'''

REPO_CSV = """Date,Value,Source
2026-12-15,3.13,BoC Valet BD.CDN.2YR.DQ.YLD
2026-12-16,3.13,BoC Valet BD.CDN.2YR.DQ.YLD
"""


def _transport(status, body):
    payload = body if isinstance(body, bytes) else body.encode("utf-8")

    def transport(method, url, headers, req_body, ct, rt, tt):
        return status, {"content-type": "text/csv", "date": "Mon, 21 Dec 2026 01:00:00 GMT"}, payload

    return transport


class ParseValet(unittest.TestCase):
    def test_last_observation_comes_from_response_dates(self):
        rows = P.parse_valet_csv(VALET_CSV)
        self.assertEqual(rows[-1], ("2026-12-16", 3.13))
        self.assertEqual([d for d, _ in rows], ["2026-12-15", "2026-12-16"])

    def test_empty_or_missing_series_is_loud(self):
        with self.assertRaises(ValueError):
            P.parse_valet_csv("")
        with self.assertRaises(ValueError):
            P.parse_valet_csv('"OBSERVATIONS"\n"date","OTHER"\n"2026-12-16","1"\n')


class ProbeWritesEvidenceOnly(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        os.makedirs(os.path.join(self.tmp, "data"))
        self.csv = os.path.join(self.tmp, "data", P.FNAME)
        Path(self.csv).write_text(REPO_CSV, encoding="utf-8")
        self.before = Path(self.csv).read_bytes()
        ING.TEST_TRANSPORT = _transport(200, VALET_CSV)
        ING.TEST_CLOCK = Clock(datetime(2026, 12, 21, 0, 56, tzinfo=timezone.utc).timestamp())
        self.addCleanup(lambda: setattr(ING, "TEST_TRANSPORT", None))
        self.addCleanup(lambda: setattr(ING, "TEST_CLOCK", None))

    def test_successful_query_without_novelty_records_evidence_and_leaves_csv(self):
        rc = P.run(root=self.tmp)
        self.assertEqual(rc, 0)
        self.assertEqual(Path(self.csv).read_bytes(), self.before)
        ev_path = os.path.join(self.tmp, "data", "_ingest", "evidence", P.FNAME + ".jsonl")
        lines = [json.loads(x) for x in Path(ev_path).read_text(encoding="utf-8").splitlines() if x.strip()]
        self.assertEqual(len(lines), 1)
        rec = lines[0]
        self.assertTrue(rec["ok"])
        self.assertEqual(rec["src_max"], "2026-12-16")
        self.assertEqual(rec["repo_max_before"], "2026-12-16")
        self.assertFalse(rec["wrote"])
        self.assertEqual(rec["obs"], [])
        self.assertEqual(rec["responses"][0]["url"], P.VALET_URL)
        self.assertNotEqual(rec["src_max"], datetime.now(timezone.utc).date().isoformat())

    def test_freshness_labels_consultada_sin_novedad_from_valet_evidence(self):
        P.run(root=self.tmp)
        ev_path = os.path.join(self.tmp, "data", "_ingest", "evidence", P.FNAME + ".jsonl")
        downloads = [json.loads(x) for x in Path(ev_path).read_text(encoding="utf-8").splitlines() if x.strip()]
        self.assertEqual(downloads[0]["query_utc"], "2026-12-21T00:56:00Z")
        cause, cert, _ = FR.classify_cause(
            P.FNAME,
            datetime(2026, 12, 17).date(),
            datetime(2026, 12, 18, 16, 0, tzinfo=timezone.utc),
            datetime(2026, 12, 21, 1, 0, tzinfo=timezone.utc),
            scheduled=[("FINAL", datetime(2026, 12, 18, 21, 30, tzinfo=timezone.utc))],
            runs=[{"source": "step", "run_id": "acm", "started_utc": "2026-12-18T21:40:00Z",
                   "rc": 0, "files": {}}],
            downloads=downloads,
            evidence_available=True,
        )
        self.assertEqual((cause, cert), ("CONSULTADA_SIN_NOVEDAD", "registrada"))

    def test_http_failure_does_not_write_ok_evidence_or_touch_csv(self):
        ING.TEST_TRANSPORT = _transport(503, b"busy")
        rc = P.run(root=self.tmp)
        self.assertEqual(rc, 1)
        self.assertEqual(Path(self.csv).read_bytes(), self.before)
        ev_path = os.path.join(self.tmp, "data", "_ingest", "evidence", P.FNAME + ".jsonl")
        self.assertFalse(os.path.exists(ev_path))


class JpPolicyEvidence(unittest.TestCase):
    def test_jp_entry_matches_boj_hike_effective_21_dec(self):
        ev = json.loads((ROOT / "sources" / "policy_evidence.json").read_text())["policies"]["JP_POLICY.csv"]
        self.assertEqual(ev["rate"], 1.5)
        self.assertEqual(ev["effective_on_or_before"], "2026-12-21")
        self.assertEqual(ev["source"], "https://www.boj.or.jp/en/mopo/mpmdeci/mpr_2026/k261218a.pdf")
        self.assertTrue(ev["calendar_source"].startswith("https://www.boj.or.jp/"))


class Wiring(unittest.TestCase):
    def test_probe_runs_after_acm_without_touching_acm_g8(self):
        daily = (ROOT / ".github" / "workflows" / "daily_update.yml").read_text(encoding="utf-8")
        self.assertIn("python scripts/probe_boc_valet_evidence.py", daily)
        self.assertLess(daily.index("scripts/acm_g8.py USD EUR JPY GBP CAD AUD"),
                        daily.index("scripts/probe_boc_valet_evidence.py"))
        late = (ROOT / "scripts" / "tools" / "refresh_feeds.py").read_text(encoding="utf-8")
        self.assertIn("probe_boc_valet_evidence.py", late)
        acm = (ROOT / "scripts" / "acm_g8.py").read_text(encoding="utf-8")
        self.assertNotIn("probe_boc_valet_evidence", acm)


if __name__ == "__main__":
    unittest.main()
