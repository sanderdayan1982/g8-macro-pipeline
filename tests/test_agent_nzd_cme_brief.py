"""Pre-Mesa: NZD_OCR evidence window, C1 public projection, intraday brief.as_of.options."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "tools"))
import cme_public_projection as P  # noqa: E402
import preserve_brief_options_asof as KEEP  # noqa: E402

WF = ROOT / ".github" / "workflows" / "intraday_fetch.yml"


def _require_iso_date(testcase, value):
    """Live public as_of must be a non-empty YYYY-MM-DD calendar date."""
    testcase.assertIsInstance(value, str)
    testcase.assertTrue(value)
    testcase.assertRegex(value, r"^\d{4}-\d{2}-\d{2}$")
    parsed = date.fromisoformat(value)
    testcase.assertEqual(value, parsed.isoformat())
    return value


C1_SHADOW = {
    "schema": "cme-options-c2-shadow-1",
    "mode": "SHADOW",
    "session": "2026-12-17",
    "currencies": {
        "EUR": {"map_status": "READABLE"},
        "JPY": {"map_status": "THIN_ONE_SIDED"},
        "GBP": {"map_status": "THIN_ONE_SIDED"},
        "AUD": {"map_status": "THIN_ONE_SIDED"},
        "CAD": {"map_status": "THIN_ONE_SIDED"},
        "CHF": {"map_status": "THIN_ONE_SIDED"},
        "NZD": {"map_status": "NO_CME_OPTIONS"},
    },
}


class NzdOcrEvidence(unittest.TestCase):
    def test_nzd_ocr_renewed_with_seven_day_cap(self):
        ev = json.loads((ROOT / "sources" / "policy_evidence.json").read_text())["policies"]["NZD_OCR.csv"]
        verified = datetime.fromisoformat(ev["verified_at"].replace("Z", "+00:00"))
        expires = datetime.fromisoformat(ev["expires_at"].replace("Z", "+00:00"))
        self.assertEqual(ev["rate"], 3.0)
        self.assertEqual(ev["effective_on_or_before"], "2026-12-10")
        self.assertTrue(verified < expires <= verified + timedelta(days=7))
        self.assertGreaterEqual(verified.date().isoformat(), "2026-12-20")
        self.assertTrue(ev["source"].startswith("https://www.rbnz.govt.nz/"))
        self.assertEqual(ev["next_review_at"][:10], "2027-02-10")


class C1PublicProjection(unittest.TestCase):
    def test_c1_shadow_mode_is_not_unavailable(self):
        out = P.project(C1_SHADOW)
        self.assertEqual(out["status"], "SHADOW")
        self.assertEqual(out["as_of"], "2026-12-17")
        self.assertEqual(out["currencies"]["EUR"]["status"], "READABLE")
        self.assertEqual(out["currencies"]["NZD"]["status"], "NO_CME_OPTIONS")
        self.assertNotEqual(out["status"], "UNAVAILABLE")

    def test_c1_map_status_without_mode_is_present(self):
        doc = dict(C1_SHADOW)
        doc.pop("mode")
        out = P.project(doc)
        self.assertEqual(out["status"], "OK")
        self.assertEqual(out["as_of"], "2026-12-17")

    def test_missing_source_stays_unavailable(self):
        out = P.emit({})
        self.assertEqual(out["status"], "UNAVAILABLE")

    def test_versioned_c1_public_is_not_unavailable(self):
        doc = json.loads((ROOT / "data" / "public" / "CME_C1_public.json").read_text())
        self.assertNotEqual(doc.get("status"), "UNAVAILABLE")
        _require_iso_date(self, doc.get("as_of"))
        self.assertIn("currencies", doc)


class PreserveBriefOptions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "data" / "alerts").mkdir(parents=True)
        (self.root / "data" / "public").mkdir(parents=True)
        self._orig = (KEEP.ROOT, KEEP.BRIEF, KEEP.SURFACE, KEEP.PUBLIC_SURFACE)
        KEEP.ROOT = str(self.root)
        KEEP.BRIEF = str(self.root / "data" / "alerts" / "brief.json")
        KEEP.SURFACE = str(self.root / "data" / "OPTIONS_SURFACE.json")
        KEEP.PUBLIC_SURFACE = str(self.root / "data" / "public" / "CME_OPTIONS_SURFACE_public.json")

    def tearDown(self):
        KEEP.ROOT, KEEP.BRIEF, KEEP.SURFACE, KEEP.PUBLIC_SURFACE = self._orig

    def _write_brief(self, options):
        Path(KEEP.BRIEF).write_text(json.dumps({"as_of": {"options": options, "rates": "2026-12-18"}}), encoding="utf-8")

    def test_keeps_existing_session_date(self):
        self._write_brief("2026-12-17")
        brief = json.loads(Path(KEEP.BRIEF).read_text())
        day, source = KEEP.restore(brief)
        self.assertEqual((day, source), ("2026-12-17", "kept"))

    def test_restores_null_from_public_surface(self):
        self._write_brief(None)
        Path(KEEP.PUBLIC_SURFACE).write_text(json.dumps({"status": "OK", "as_of": "2026-12-17"}), encoding="utf-8")
        brief = json.loads(Path(KEEP.BRIEF).read_text())
        day, source = KEEP.restore(brief)
        self.assertEqual(day, "2026-12-17")
        self.assertEqual(source, "CME_OPTIONS_SURFACE_public")
        self.assertEqual(brief["as_of"]["options"], "2026-12-17")
        self.assertEqual(brief["as_of"]["rates"], "2026-12-18")

    def test_prefers_options_surface_latest_session(self):
        self._write_brief(None)
        Path(KEEP.SURFACE).write_text(json.dumps({"latest_session": "2026-12-18"}), encoding="utf-8")
        Path(KEEP.PUBLIC_SURFACE).write_text(json.dumps({"as_of": "2026-12-17"}), encoding="utf-8")
        brief = json.loads(Path(KEEP.BRIEF).read_text())
        day, source = KEEP.restore(brief)
        self.assertEqual((day, source), ("2026-12-18", "OPTIONS_SURFACE"))

    def test_does_not_invent_a_date(self):
        self._write_brief(None)
        brief = json.loads(Path(KEEP.BRIEF).read_text())
        day, source = KEEP.restore(brief)
        self.assertIsNone(day)
        self.assertEqual(source, "missing")
        self.assertIsNone(brief["as_of"]["options"])


class IntradayWorkflow(unittest.TestCase):
    def test_pulls_options_surface_and_preserves_brief_as_of(self):
        text = WF.read_text(encoding="utf-8")
        self.assertIn('private_data.py pull "$RUNNER_TEMP/g8data" --rows 6,11,12', text)
        self.assertIn("python3 scripts/tools/private_data.py public-alerts", text)
        self.assertIn("python3 scripts/tools/preserve_brief_options_asof.py", text)
        self.assertLess(text.index("Private data pull"), text.index("dashboard_alerts.py"))
        self.assertLess(text.index("dashboard_alerts.py"), text.index("preserve_brief_options_asof.py"))
        self.assertLess(text.index("public-alerts"), text.index("git add data/"))
        self.assertIn("git reset -q -- data/alerts/private", text)


class LivePreserveCli(unittest.TestCase):
    def test_cli_restores_null_options_from_repo_public_surface(self):
        public = json.loads((ROOT / "data" / "public" / "CME_OPTIONS_SURFACE_public.json").read_text())
        as_of = _require_iso_date(self, public.get("as_of"))
        with tempfile.TemporaryDirectory() as tmp:
            brief_path = Path(tmp) / "brief.json"
            brief_path.write_text(json.dumps({"as_of": {"options": None}}), encoding="utf-8")
            # CI pulls private OPTIONS_SURFACE.json (row 6). Restore prefers that
            # file over the public projection, so hide it and keep the repo public surface.
            missing_surface = Path(tmp) / "OPTIONS_SURFACE.json"
            env = os.environ.copy()
            # Point the helper at a temp brief while leaving the repo public surface readable.
            script = (
                "import preserve_brief_options_asof as K, json, pathlib\n"
                "K.BRIEF = %r\n"
                "K.SURFACE = %r\n"
                "raise SystemExit(K.main())\n"
            ) % (str(brief_path), str(missing_surface))
            proc = subprocess.run(
                [sys.executable, "-c", script],
                cwd=str(ROOT / "scripts" / "tools"),
                capture_output=True,
                text=True,
                env=env,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            doc = json.loads(brief_path.read_text())
            self.assertEqual(doc["as_of"]["options"], as_of)


if __name__ == "__main__":
    unittest.main()
