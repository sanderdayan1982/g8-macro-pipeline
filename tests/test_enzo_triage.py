"""enzo_triage: cada incidencia recibe una acción y ninguna desaparece (orden de Sander 24-dic-2026)."""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts", "tools"))
import enzo_triage as T  # noqa: E402


def row(f, state="STALE", have="2026-12-20", exp="2026-12-22", flags=(), **kw):
    return dict({"file": f, "state": state, "have_max": have, "expected_obs": exp, "flags": list(flags)}, **kw)


class Triage(unittest.TestCase):
    def build(self, issues, latest=None, feeds=(), gaps=()):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "_ingest", "latest"))
            with open(os.path.join(d, "_ingest", "health.json"), "w") as fh:
                json.dump({"generated_utc": "2026-12-24T10:00:00Z", "issues": issues, "feeds": list(feeds),
                           "source_gaps": [{"file": g} for g in gaps]}, fh)
            for name, doc in (latest or {}).items():
                with open(os.path.join(d, "_ingest", "latest", name), "w") as fh:
                    json.dump(doc, fh)
            return T.build(d)

    def action(self, *a, **kw):
        return {r["file"]: r["action"] for r in self.build(*a, **kw)["issues"]}

    def test_on_time_data_needs_no_repair(self):
        r = row("A.csv", "CURRENT", "2026-12-22", "2026-12-22", ["LAST_FETCH_FAILED"])
        self.assertEqual(self.action([r]), {"A.csv": "DEJAR"})

    def test_late_data_is_never_silenced_by_a_failed_attempt(self):
        r = row("A.csv", "CURRENT", "2026-12-21", "2026-12-22", ["LAST_FETCH_FAILED"])
        self.assertEqual(self.action([r]), {"A.csv": "RELANZAR"})

    def test_failure_class_decides_the_action(self):
        def fetch(cls):
            return {"actions__f.json": {"job": "fetch_a", "rc": 1, "files": {"A.csv": {}}, "requests": [{"cls": cls}]}}
        for cls, want in (("FAIL_TRANSIENT", "RELANZAR"), ("FAIL_ACCESS", "DESDE_VPS"), ("FAIL_INVALID", "ARREGLAR")):
            self.assertEqual(self.action([row("A.csv")], fetch(cls)), {"A.csv": want}, cls)

    def test_a_fetcher_that_ended_well_through_its_fallback_is_not_a_failure(self):
        doc = {"f.json": {"job": "bis", "rc": 0, "files": {"A.csv": {}}, "requests": [{"cls": "FAIL_TRANSIENT"}, {"cls": "OK"}]}}
        self.assertEqual(self.action([row("A.csv", "BEHIND_INPUTS")], doc), {"A.csv": "ESPERAR"})

    def test_source_gap_and_weekly_source(self):
        issues = [row("GBP_BILL_6M.csv", "SOURCE_RANGE_GAP", status="SOURCE_GAP"), row("ACM_G8_GBP.csv"),
                  row("ACM_G8_AUD.csv", "BEHIND_INPUTS", "2026-12-16"), row("ACM_G8_USD.csv", "BEHIND_INPUTS", "2026-12-22", "2026-12-23")]
        feeds = [row("RY_G8_AUD.csv", "NO_PUBLICATION", "2026-12-16", "2026-12-16"), row("RY_G8_USD.csv", "CURRENT", "2026-12-23")]
        self.assertEqual(self.action(issues, feeds=feeds, gaps=["GBP_BILL_6M.csv"]),
                         {"GBP_BILL_6M.csv": "DEJAR", "ACM_G8_GBP.csv": "DEJAR", "ACM_G8_AUD.csv": "DEJAR", "ACM_G8_USD.csv": "ESPERAR"})

    def test_root_cause_is_separated_from_its_victims(self):
        job = {"job": "daily", "run_id": "1", "restored": [], "steps": [
            {"name": "bis", "rc": 0, "secs": 151}, {"name": "acm_g8", "rc": 1, "secs": 51}, {"name": "x", "rc": 3, "secs": 0}]}
        p = self.build([], {"actions__job_daily.json": job})["passes"][0]
        self.assertEqual((p["broken"], p["skipped"], p["slowest"]), (["acm_g8"], ["x"], "bis 151 s"))

    def test_missing_health_file_is_a_loud_failure(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(T.main(["--data-dir", d]), 1)

    def test_same_groups_as_the_page_header(self):
        with open(os.path.join(ROOT, "docs", "js", "health.js"), encoding="utf-8") as fh:
            js = fh.read()
        for word in T.ON_TIME | T.MILD:
            self.assertIn(word, js)


if __name__ == "__main__":
    unittest.main()
