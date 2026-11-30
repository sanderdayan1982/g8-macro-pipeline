import re
import shlex
import unittest
from pathlib import Path

import yaml


WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/freshness_snapshot.yml"


class FreshnessSnapshotSkipNetlifyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = WORKFLOW.read_text(encoding="utf-8")
        cls.workflow = yaml.safe_load(cls.source)

    def test_all_commit_lines_skip_netlify(self):
        commits = [
            line for line in self.source.splitlines()
            if re.search(r"\bgit\s+commit\s+-m\b", line)
        ]
        self.assertTrue(commits, "Expected at least one git commit -m line")
        for line in commits:
            with self.subTest(line=line.strip()):
                args = shlex.split(line, comments=True)
                message_index = args.index("-m") + 1
                self.assertLess(message_index, len(args), "Expected a git commit message")
                self.assertIn("[skip netlify]", args[message_index])

    def test_publish_step_stages_only_dashboard_snapshots(self):
        steps = self.workflow["jobs"]["snapshot"]["steps"]
        publish_steps = [
            step for step in steps
            if step.get("name") == "Publish only dashboard snapshots"
        ]
        self.assertEqual(len(publish_steps), 1)
        staged_paths = [
            path
            for line in publish_steps[0]["run"].splitlines()
            if re.match(r"\s*git\s+add\b", line)
            for path in shlex.split(line, comments=True)[2:]
        ]
        self.assertCountEqual(
            staged_paths, ["data/alerts/brief.json", "data/_ingest/health.json"]
        )

    def test_triggers_are_unchanged(self):
        # PyYAML's SafeLoader resolves the unquoted `on` key to True.
        triggers = self.workflow.get("on", self.workflow.get(True))
        self.assertEqual(triggers, {
            "workflow_dispatch": None,
            "push": {
                "branches": ["main"],
                "paths": ["docs/actas/ACTA_FRESHNESS_COMPLETION_20261004.md"],
            },
        })
