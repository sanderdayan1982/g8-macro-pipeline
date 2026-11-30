import csv
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
sys.path.insert(0, str(ROOT / "scripts"))

import freshness_report
from freshness_report import TreeSource
from g8common import runlog
from ingest_watch import check_executors
from tools import refresh_feeds


def source_rows(name):
    with (ROOT / "sources" / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def tona_executor():
    return next(row for row in source_rows("executors.csv")
                if (row["executor_id"], row["job"]) == ("vps-prod", "fetch_tona"))


class TonaActionsTests(unittest.TestCase):
    def test_workflows_have_no_direct_tona_step(self):
        paths = sorted(WORKFLOWS.glob("*.yml")) + sorted(WORKFLOWS.glob("*.yaml"))
        self.assertTrue(paths)
        for path in paths:
            workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
            # PyYAML also parses `on` as True; the workflow jobs still use string keys.
            for job, config in workflow.get("jobs", {}).items():
                for step in config.get("steps", []):
                    with self.subTest(workflow=path.name, job=job, step=step.get("id") or step.get("name")):
                        self.assertNotIn("fetch_tona.py", step.get("run", ""))
                        self.assertNotRegex(step.get("id", ""), r"(?i)\btona\b")
                        self.assertNotRegex(step.get("name", ""), r"(?i)\btona\b")

    def test_refresh_groups_omit_tona_and_preserve_asia_order(self):
        for name, group in refresh_feeds.GROUPS.items():
            with self.subTest(group=name):
                self.assertNotIn("fetch_tona.py", [job[1] for job in group])
        self.assertEqual(refresh_feeds.GROUPS["ASIA"], [
            ("aonia", "fetch_aonia.py"),
            ("aud_bills", "fetch_aud_bills.py"),
            ("jpy_bills", "fetch_jpy_bills.py"),
            ("jpy_real", "fetch_jpy_real.py"),
        ])

    def test_daily_summary_has_no_tona_step_reference(self):
        self.assertNotIn("steps.tona", (WORKFLOWS / "daily_update.yml").read_text(encoding="utf-8"))


class IngestExecutorTests(unittest.TestCase):
    def run_ingest(self, expected, configured=None):
        env = os.environ.copy()
        env.pop("G8_INGEST_EXECUTOR", None)
        if configured is not None:
            env["G8_INGEST_EXECUTOR"] = configured
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run([sys.executable, "-c", """
import sys
sys.path.insert(0, 'scripts')
from g8common import ingest

print(ingest.EXECUTOR)
ctx = ingest.Ingest('fetch_tona', root=sys.argv[1], env={})
sys.exit(ctx.finish(0))
""", directory], cwd=ROOT, env=env, check=True, capture_output=True, text=True)
            self.assertEqual(result.stdout.strip(), expected)
            data = Path(directory) / "data" / "_ingest"
            latest = data / "latest" / f"{expected}__fetch_tona.json"
            pointer = json.loads(latest.read_text(encoding="utf-8"))
            self.assertEqual(pointer["executor"], expected)
            self.assertEqual(latest, Path(directory) / runlog.latest_path(expected, "fetch_tona"))
            runs = list((data / "runs" / expected / "fetch_tona").glob("*.jsonl"))
            self.assertEqual(len(runs), 1)
            self.assertEqual(json.loads(runs[0].read_text(encoding="utf-8")), pointer)
        return result.stderr

    def test_default_executor_is_actions(self):
        self.assertEqual(self.run_ingest("actions"), "")

    def test_vps_executor_separates_pointer_and_runs(self):
        self.assertEqual(self.run_ingest("vps-prod", configured="vps-prod"), "")

    def test_invalid_executor_falls_back_to_actions_with_warning(self):
        for value in ("VPS-PROD", ""):
            with self.subTest(value=value):
                self.assertIn("G8_INGEST_EXECUTOR", self.run_ingest("actions", configured=value))


class MonitoringConfigTests(unittest.TestCase):
    def test_vps_job_schedule_and_activation(self):
        row = tona_executor()
        self.assertEqual({key: row[key] for key in (
            "timezone", "run_times_local", "days", "alert_after_min", "active_from", "recovery", "provisional",
        )}, {
            "timezone": "Africa/Malabo",
            "run_times_local": "03:30",
            "days": "mon-fri",
            "alert_after_min": "225",
            "active_from": "",
            "recovery": "timer systemd g8-tona-daily (no dispatcher); reintento 06:30 WAT solo si a las 03:30 no hubo dato nuevo",
            "provisional": "Y",
        })
        self.assertIn("t431u", row["justification"])

    def test_freshness_sources_list_vps_first(self):
        row = next(row for row in source_rows("freshness_outputs.csv") if row["file"] == "TONA.csv")
        self.assertEqual(row["sources"].split("|"), [
            "vps:fetch_tona", "actions:fetch_tona", "step:tona", "mac:JP-TONA/tona",
        ])

    def test_freshness_cli_passes_vps_schedule_to_build(self):
        at = "2026-11-30T04:00:00Z"
        with tempfile.TemporaryDirectory() as root, \
                mock.patch.object(freshness_report.FR.SC, "load_vps_passes") as load, \
                mock.patch.object(freshness_report, "build", return_value={"at_utc": at, "counts": {}}) as build, \
                mock.patch.object(freshness_report, "current_engine"), \
                mock.patch.object(freshness_report, "compare", return_value={"summary": {}}):
            self.assertEqual(freshness_report.main(["--root", root, "--at", at]), 0)
        load.assert_called_once_with(root)
        self.assertIs(build.call_args.kwargs["source_passes"], load.return_value)

    def test_freshness_executions_filter_by_executor_job_and_record_type(self):
        with tempfile.TemporaryDirectory() as directory:
            latest = Path(directory) / runlog.LATEST_DIR
            latest.mkdir(parents=True)
            for name, record in {
                "actions-record": {"executor": "actions", "job": "fetch_tona"},
                "vps-record": {"executor": "vps-prod", "job": "fetch_tona"},
                "other-job": {"executor": "vps-prod", "job": "other"},
                "step-ledger": {"executor": "vps-prod", "job": "fetch_tona", "steps": []},
            }.items():
                (latest / f"{name}.json").write_text(json.dumps(dict(record, run_id=name)), encoding="utf-8")
            source = TreeSource(directory)
            actions = source.executions("actions:fetch_tona")
            vps = source.executions("vps:fetch_tona")
            self.assertEqual([(rec["run_id"], rec["source"]) for rec in actions], [("actions-record", "actions")])
            self.assertEqual([(rec["run_id"], rec["source"]) for rec in vps], [("vps-record", "vps")])
            self.assertEqual(actions[0].keys(), vps[0].keys())


class ExecutorWatchTests(unittest.TestCase):
    def check_tona(self, active_from="", started_utc=None):
        row = tona_executor()
        row["active_from"] = active_from
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sources = root / "sources"
            sources.mkdir()
            with (sources / "executors.csv").open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(row))
                writer.writeheader()
                writer.writerow(row)
            if started_utc is not None:
                pointer = root / runlog.latest_path("vps-prod", "fetch_tona")
                pointer.parent.mkdir(parents=True)
                pointer.write_text(json.dumps({"started_utc": started_utc}), encoding="utf-8")
            alerts, info = {}, []
            # Monday, 07:16 WAT, one minute after the alert deadline.
            check_executors(directory, datetime(2026, 11, 30, 6, 16, tzinfo=timezone.utc), alerts, info)
        return alerts, info

    def test_pending_install_has_info_and_no_alert(self):
        alerts, info = self.check_tona()
        self.assertEqual(alerts, {})
        self.assertEqual(len(info), 1)
        self.assertIn("vps-prod/fetch_tona: vigilancia PENDIENTE-INSTALAR", info[0])

    def test_ingest_pointer_for_retry_satisfies_the_slot(self):
        self.assertEqual(self.check_tona("2026-11-30", "2026-11-30T05:30:00Z"), ({}, []))

    def test_missing_pointer_after_deadline_alerts(self):
        alerts, info = self.check_tona("2026-11-30")
        self.assertEqual(set(alerts), {"exec:vps-prod:fetch_tona:missing"})
        self.assertEqual(info, [])

    def test_slot_before_activation_does_not_require_pointer(self):
        self.assertEqual(self.check_tona("2026-11-30T02:31:00Z"), ({}, []))
        alerts, _ = self.check_tona("2026-11-30T02:30:00Z")
        self.assertEqual(set(alerts), {"exec:vps-prod:fetch_tona:missing"})


class TonaHealthTests(unittest.TestCase):
    def test_health_waits_until_vps_slot(self):
        import shutil

        import health_monitor as health

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copytree(ROOT / "sources", root / "sources")
            (root / "data").mkdir()
            (root / "data" / "TONA.csv").write_text("DATE,OPEN\n20260930,0.5\n", encoding="utf-8")

            for minute, expected in ((29, "PENDING"), (30, "LATE")):
                with self.subTest(minute=minute):
                    now = datetime(2026, 10, 5, 2, minute, tzinfo=timezone.utc)
                    report = health.build(root, now)
                    tona = next(item for item in report["feeds"] if item["file"] == "TONA.csv")
                    self.assertEqual(tona["status"], expected)

    def test_health_uses_failure_status_of_configured_vps_writer(self):
        import health_monitor as health

        now = datetime(2026, 11, 30, 6, tzinfo=timezone.utc)
        for rc, actions_finished, expected in (
            (0, "2026-11-27T03:00:00Z", "CURRENT"),
            (0, "2026-11-30T05:32:00Z", "CURRENT"),
            (1, "2026-11-27T03:00:00Z", "ERROR"),
            (None, "2026-11-27T03:00:00Z", "ERROR"),
        ):
            with self.subTest(rc=rc, actions_finished=actions_finished):
                row = {"file": "TONA.csv", "state": "CURRENT", "have_max": "2026-11-27", "facts": {"by_source": {
                    "actions:fetch_tona": {"rc": 1, "finished_utc": actions_finished},
                }}}
                if rc is not None:
                    row["facts"]["by_source"]["vps:fetch_tona"] = {"rc": rc, "finished_utc": "2026-11-30T05:31:00Z"}
                report = health.build(ROOT, now, report={"outputs": [row]})
                tona = next(item for item in report["feeds"] if item["file"] == "TONA.csv")
                self.assertEqual(tona["status"], expected)
                self.assertEqual("LAST_FETCH_FAILED" in tona["flags"], expected == "ERROR")


if __name__ == "__main__":
    unittest.main()
