# Acta FREQUENCY_CEILING_20261005: quarterly manual fallback removed from presentation only.
"""F3 — motor de frescura en paralelo (g8common/freshness.py, scripts/freshness_report.py): criterios A1–A5 de la
propuesta v3. Solo local: calendarios y reglas reales del repo, datos sintéticos o el historial de git (ed9ed64)."""
import csv
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "scripts", "tools"))
from g8common import freshness as FR  # noqa: E402
from g8common import ingest as ING, g8http  # noqa: E402
import freshness_report as FRR  # noqa: E402

UTC = timezone.utc
RULES, PARAMS, OUTPUTS, CALS = FR.load_config(ROOT)
OUT = {o["file"]: o for o in OUTPUTS}
BASE_REF = "ed9ed64"


def T(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%MZ").replace(tzinfo=UTC)


def D(s):
    return date.fromisoformat(s)


def ev(file, now, have, **kw):
    o = OUT[file]
    return FR.evaluate(o, RULES[o["rule_id"]], PARAMS[o["rule_id"]], CALS, now,
                       None if have is None else {D(x) for x in have}, **kw)


def has_git_ref():
    try:
        subprocess.run(["git", "-C", ROOT, "cat-file", "-e", BASE_REF + "^{commit}"], check=True, capture_output=True)
        return True
    except (OSError, subprocess.CalledProcessError):
        return False


# ── A4 · estados y márgenes ─────────────────────────────────────────────────────────────────────────────────────
class States(unittest.TestCase):
    def test_timed_due_overdue_stale_transitions(self):
        # €STR: obs del 21-sep se publica el 22-sep 08:00 CEST (06:00Z); G = 60 min
        self.assertEqual(ev("ESTR.csv", T("2026-09-22T05:59Z"), ["2026-09-18"])["state"], "CURRENT")
        r = ev("ESTR.csv", T("2026-09-22T06:30Z"), ["2026-09-18"])
        self.assertEqual((r["state"], r["due_obs"], r["overdue_at"]), ("DUE", "2026-09-21", "2026-09-22T07:00:00Z"))
        r = ev("ESTR.csv", T("2026-09-22T07:00Z"), ["2026-09-18"])
        self.assertEqual((r["state"], r["missing"]), ("OVERDUE", ["2026-09-21"]))
        r = ev("ESTR.csv", T("2026-09-23T07:00Z"), ["2026-09-18"])
        self.assertEqual((r["state"], r["missing"]), ("STALE", ["2026-09-21", "2026-09-22"]))
        self.assertEqual(ev("ESTR.csv", T("2026-09-23T07:00Z"), ["2026-09-22"])["state"], "CURRENT")

    def test_g_never_makes_missing_data_current(self):
        for m in range(0, 24 * 60, 15):
            now = T("2026-09-22T00:00Z") + timedelta(minutes=m)
            r = ev("ESTR.csv", now, ["2026-09-17"])            # falta el 18 (exigible desde el 21 07:00Z)
            self.assertIn(r["state"], FR.LATE_STATES, now)

    def test_holiday_does_not_hide_previous_gap(self):
        # 25-dic-2026 festivo TARGET: si ya faltaba la obs del 23-dic, sigue OVERDUE durante el festivo
        r = ev("ESTR.csv", T("2026-12-25T12:00Z"), ["2026-12-22"])
        self.assertEqual((r["state"], r["missing"]), ("OVERDUE", ["2026-12-23"]))
        self.assertEqual(ev("ESTR.csv", T("2026-12-25T12:00Z"), ["2026-12-23"])["state"], "NO_PUBLICATION")

    def test_unknown_hour_pending_then_overdue_at_end_of_local_day_no_extra_day(self):
        # bills EE. UU.: obs del 21-sep se publica el 22-sep a hora desconocida (Nueva York)
        r = ev("US_BILL_3M.csv", T("2026-09-22T20:00Z"), ["2026-09-18"])
        self.assertEqual((r["state"], r["due_obs"]), ("PENDING_TIME_UNKNOWN", "2026-09-21"))
        self.assertEqual(ev("US_BILL_3M.csv", T("2026-09-23T03:59Z"), ["2026-09-18"])["state"], "PENDING_TIME_UNKNOWN")
        r = ev("US_BILL_3M.csv", T("2026-09-23T04:00Z"), ["2026-09-18"])   # medianoche de Nueva York del 23
        self.assertEqual((r["state"], r["missing"], r["overdue_since"]), ("OVERDUE", ["2026-09-21"], "2026-09-23T04:00:00Z"))

    def test_unknown_schedule_not_monitored_absent(self):
        r = ev("GB_POLICY.csv", T("2026-09-22T12:00Z"), ["2026-09-14"])
        self.assertEqual(r["state"], "UNKNOWN_SCHEDULE")
        self.assertEqual(r["age_days"], 8)                           # el hecho se muestra, no se oculta
        self.assertEqual(ev("S01B.json", T("2026-09-22T12:00Z"), ["2026-09-22"])["state"], "NOT_MONITORED")
        self.assertEqual(ev("SOFR.csv", T("2026-09-22T12:00Z"), None)["state"], "NO_OBS_DATE")
        self.assertEqual(ev("NZD_CASH_ON.csv", T("2026-09-22T12:00Z"), ["2026-09-11"])["state"], "STALE")  # t655u (OWNER 13-dic-2026): NZ_CASH deja de ser model none

    def test_facts_axis_is_kept_whatever_the_state(self):
        facts = {"status": "FAIL", "errors": ["HTTP 503"]}
        r = ev("ESTR.csv", T("2026-09-22T05:00Z"), ["2026-09-18"], facts=facts)
        self.assertEqual((r["state"], r["facts"]), ("CURRENT", facts))

    def test_provisional_rule_is_flagged(self):
        r = ev("CORRA.csv", T("2026-09-23T12:00Z"), ["2026-09-18"])
        self.assertIn("RULE_PROVISIONAL", r["flags"])
        self.assertNotIn("RULE_PROVISIONAL", ev("ESTR.csv", T("2026-09-23T12:00Z"), ["2026-09-18"])["flags"])



# ── C3-1 · la causa sale de lo EJECUTADO, nunca de un cron programado ─────────────────────────────────────────
class Cause(unittest.TestCase):
    """ESTR: la obs del 21-sep se publica el 22-sep 06:00Z; las pasadas activas son EU (13:17Z) y FINAL (21:30Z)."""
    NOW = T("2026-09-22T22:00Z")                                     # la FINAL ya estaba programada (21:30Z)

    def cause(self, runs=None, downloads=None, now=None, evidence_available=True):
        r = ev("ESTR.csv", now or self.NOW, ["2026-09-18"], passes=FR.SC.load_passes(ROOT), runs=runs or [],
               evidence={"ESTR.csv": downloads or []}, evidence_available=evidence_available)
        return r["cause"], r["cause_certainty"], r

    def test_scheduled_cron_without_recorded_run_is_uncertain_not_a_query(self):
        c, cert, r = self.cause()
        self.assertEqual((c, cert), ("PROGRAMADA_SIN_EJECUCION_REGISTRADA", "incierta"))
        self.assertEqual(r["cause_detail"]["scheduled_passes"], [("EU", "2026-09-22T13:17Z"), ("FINAL", "2026-09-22T21:30Z")])
        self.assertEqual(r["cause_detail"]["executed_runs"], [])
        self.assertFalse([f for f in r["flags"] if "CONSULTADA" in f])   # nunca «consultada» sin ejecución

    def test_no_scheduled_pass_is_a_configuration_fact(self):
        c, cert, _ = self.cause(now=T("2026-09-22T12:00Z"))
        self.assertEqual((c, cert), ("SIN_PASADA_PROGRAMADA", "configuracion"))

    def test_delayed_cron_that_ran_later_without_novelty(self):
        run = {"source": "actions", "run_id": "r1", "started_utc": "2026-09-22T23:40:00Z", "rc": 0,
               "requests": [{"cls": "OK"}], "files": {"ESTR.csv": {"status": "NOOP", "src_max": "2026-09-18"}}}
        c, cert, _ = self.cause(runs=[run], now=T("2026-09-22T23:50Z"))
        self.assertEqual((c, cert), ("CONSULTADA_SIN_NOVEDAD", "registrada"))

    def test_omitted_cron_before_run_then_http_failure(self):
        run = {"source": "actions", "run_id": "r2", "started_utc": "2026-09-22T21:45:00Z", "rc": 1,
               "requests": [{"cls": "FAIL_TRANSIENT", "status": 503}], "files": {}}
        c, cert, _ = self.cause(runs=[run])
        self.assertEqual((c, cert), ("EJECUTADA_CON_FALLO", "registrada"))

    def test_successful_download_without_the_date(self):
        dl = [{"ok": True, "query_utc": "2026-09-22T21:46:00Z", "src_max": "2026-09-18", "obs": []}]
        self.assertEqual(self.cause(downloads=dl)[0], "CONSULTADA_SIN_NOVEDAD")

    def test_new_download_held_is_received_not_published(self):
        dl = [{"ok": True, "query_utc": "2026-09-22T21:46:00Z", "src_max": "2026-09-21", "wrote": False,
               "obs": [{"date": "2026-09-21", "kind": "new", "accepted": False}]}]
        self.assertEqual(self.cause(downloads=dl)[0], "RECIBIDA_RETENIDA")

    def test_run_before_publication_does_not_count(self):
        run = {"source": "actions", "run_id": "r0", "started_utc": "2026-09-22T05:00:00Z", "rc": 0, "files": {}}
        self.assertEqual(self.cause(runs=[run])[0], "PROGRAMADA_SIN_EJECUCION_REGISTRADA")

    def test_historical_replay_declares_missing_evidence(self):
        _, cert, r = self.cause(evidence_available=False)
        self.assertEqual(cert, "incierta")
        self.assertIn("EVIDENCIA_NO_DISPONIBLE", r["flags"])

    def test_end_to_end_real_run_ledger_from_ingest_finish(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        shutil.copytree(os.path.join(ROOT, "sources"), os.path.join(root, "sources"))
        os.makedirs(os.path.join(root, "data"))
        with open(os.path.join(root, "data", "ESTR.csv"), "w") as fh:
            fh.write("DATE,OPEN,HIGH,LOW,CLOSE,VOLUME\n20260918,1,1,1,1,0\n")
        c = ING.Ingest("fetch_estr", root=root, now=lambda: T("2026-09-22T21:40Z").timestamp())
        c.requests_log.append({"cls": "FAIL_TRANSIENT", "status": 503, "url": "https://x.invalid"})
        c.fail("HTTP 503 agotado")
        c.finish(1)
        src = FRR.TreeSource(root)
        runs = src.runs_for(OUT["ESTR.csv"])
        self.assertEqual([(x["source"], x["rc"]) for x in runs], [("actions", 1)])   # puntero + registro, sin duplicar
        r = ev("ESTR.csv", T("2026-09-22T22:00Z"), ["2026-09-18"], passes=FR.SC.load_passes(ROOT), runs=runs)
        self.assertEqual(r["cause"], "EJECUTADA_CON_FALLO")


# ── C3R1-1 · publicación del Mac: resultado de la FUSIÓN ≠ resultado de la PUBLICACIÓN (publicador real) ────────
class MacPublication(unittest.TestCase):
    OLD = b"DATE,OPEN,HIGH,LOW,CLOSE,VOLUME\n20260922,0.9,0.9,0.9,0.9,0\n"
    NEW = OLD + b"20260923,0.95,0.95,0.95,0.95,0\n"

    def run_publisher(self, local, reject, raise_error=False):
        import contextlib
        import io
        sys.path.insert(0, os.path.join(ROOT, "mac"))
        import push_nzd_to_github as P
        from g8common import ghpublish as G
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        shutil.copytree(os.path.join(ROOT, "sources"), os.path.join(root, "sources"))
        os.makedirs(os.path.join(root, "data"))
        with open(os.path.join(root, "data", "TONA.csv"), "wb") as fh:
            fh.write(local)
        with open(os.path.join(ROOT, "sources", "registry.csv"), "rb") as fh:
            registry = fh.read()
        old = self.OLD

        class MemoryRepo(object):                          # GitHub en memoria (sin red)
            files = {"data/TONA.csv": old, "sources/registry.csv": registry}

            def publish(self, build, message, **kw):
                cur = {q: self.files.get(q) for q in build.paths}
                for q, v in self.files.items():
                    if any(q.startswith(x) for x in build.prefixes):
                        cur[q] = v
                changes, info = build(cur, "fake-head")
                if raise_error and "data/TONA.csv" in changes:
                    raise G.GitHubError("FAIL_TRANSIENT", "HTTP 503 al actualizar la rama")
                if reject and "data/TONA.csv" in changes:
                    return G.Outcome(G.CONFLICT_EXHAUSTED, info=info, attempts=3)
                self.files.update(changes)
                return G.Outcome(G.PUBLISHED, info=info, commit="fake")
        memory = MemoryRepo()
        now = T("2026-09-24T12:00Z").timestamp()
        with mock.patch.multiple(P, LOCAL_DATA=os.path.join(root, "data"), STATE_DIR=os.path.join(root, "state"),
                                 LOG_DIR=os.path.join(root, "logs"),
                                 FAMILIES=[f for f in P.FAMILIES if f[0] == "JP-TONA"],
                                 read_token=lambda: "FAKE_TEST_TOKEN", executor_id=lambda: "mac-primary",
                                 env_check=lambda: {}), \
                mock.patch.object(G, "check_token", return_value={"valid": True, "required_ok": True}), \
                mock.patch.object(P.notify, "send", return_value="DRY"), contextlib.redirect_stdout(io.StringIO()):
            P.main(["--fetch-status", "tona=0", "--fetch-started", str(now - 5)],
                   repo_factory=lambda *a: memory, now=lambda: now, cfg_dir=os.path.join(root, "no-config"))
        for q, body in memory.files.items():                 # el repo remoto tal como quedó
            os.makedirs(os.path.dirname(os.path.join(root, q)), exist_ok=True)
            with open(os.path.join(root, q), "wb") as fh:
                fh.write(body)
        src = FRR.TreeSource(root)
        return memory, src.facts_for(OUT["TONA.csv"]), src.executions("mac:JP-TONA/tona")

    def cause(self, runs):
        return FR.classify_cause("TONA.csv", D("2026-09-23"), T("2026-09-24T00:00Z"), T("2026-09-24T13:00Z"),
                                 [], runs, [], True)[0]

    def test_rejected_publication_is_not_written_and_not_a_missing_download(self):
        memory, fx, runs = self.run_publisher(self.NEW, reject=True)
        self.assertEqual(memory.files["data/TONA.csv"], self.OLD)          # remoto intacto
        f = fx["latest"]["file"]
        self.assertEqual((f["status"], f["src_max"], f["written"]), ("PUBLISH", "2026-09-23", False))
        self.assertEqual(f["publish_failed"]["outcome"], "CONFLICT_EXHAUSTED")
        self.assertEqual(fx["latest"]["rc"], 0)                            # la descarga sí fue correcta
        self.assertEqual(self.cause(runs), "DESCARGADA_PUBLICACION_FALLIDA")

    # C3R2-1 · excepción de GitHub al publicar (no conflicto): la familia falla SIN resultado por fichero
    def test_publication_exception_reaches_the_cause(self):
        memory, fx, runs = self.run_publisher(self.NEW, reject=False, raise_error=True)
        self.assertEqual(memory.files["data/TONA.csv"], self.OLD)          # remoto intacto
        self.assertEqual((fx["latest"]["family_status"], fx["latest"]["rc"]), ("PUBLISH_FAIL", 0))
        c, cert, detail = FR.classify_cause("TONA.csv", D("2026-09-23"), T("2026-09-24T00:00Z"),
                                            T("2026-09-24T13:00Z"), [], runs, [], True)
        self.assertEqual((c, cert), ("PUBLICACION_FALLIDA", "registrada"))
        self.assertNotEqual(c, "EJECUTADA_SIN_DESCARGA_DEL_FICHERO")
        self.assertEqual((detail["publish_failed"]["cls"], detail["download_rc"]), ("FAIL_TRANSIENT", 0))
        self.assertIn("503", detail["publish_failed"]["detail"])
        self.assertIn("no acreditada", detail["receipt"])                  # no afirma ni niega la recepción

    def test_successful_publication_is_written(self):
        memory, fx, runs = self.run_publisher(self.NEW, reject=False)
        self.assertEqual(memory.files["data/TONA.csv"], self.NEW)
        self.assertEqual(fx["latest"]["file"]["written"], True)
        self.assertNotIn("publish_failed", fx["latest"]["file"])

    def test_no_change_is_not_written_and_means_no_novelty(self):
        memory, fx, runs = self.run_publisher(self.OLD, reject=False)
        self.assertEqual(memory.files["data/TONA.csv"], self.OLD)
        self.assertEqual((fx["latest"]["file"]["status"], fx["latest"]["file"]["written"]), ("NOOP", False))
        self.assertEqual(self.cause(runs), "CONSULTADA_SIN_NOVEDAD")

    def test_actions_written_but_absent_from_repo(self):
        run = {"source": "actions", "run_id": "r", "started_utc": "2026-09-24T01:00:00Z", "rc": 0,
               "files": {"TONA.csv": {"status": "PUBLISH", "src_max": "2026-09-23", "written": True}}}
        self.assertEqual(self.cause([run]), "ESCRITA_SIN_CONSTAR_EN_REPO")   # commit/push no confirmado


# ── C3-2 · hechos de Actions (también sin publicación), g8step y latido del Mac ──────────────────────────────
class Facts(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        shutil.copytree(os.path.join(ROOT, "sources"), os.path.join(self.root, "sources"))
        os.makedirs(os.path.join(self.root, "data", "_ingest", "latest"))

    def ingest(self, job, at, fail=None, publish=None):
        c = ING.Ingest(job, root=self.root, now=lambda: T(at).timestamp())
        c.requests_log.append({"cls": "FAIL_TRANSIENT" if fail else "OK", "status": 503 if fail else 200,
                               "url": "https://x.invalid"})
        for f, data in (publish or {}).items():
            c.publish(f, data)
        if fail:
            c.fail(fail)
        c.finish(1 if fail else 0)

    def facts(self, f):
        return FRR.TreeSource(self.root).facts_for(OUT[f])

    def test_failure_before_publishing_is_kept(self):
        self.ingest("fetch_sofr", "2026-09-24T12:00Z", fail="HTTP 503 agotado")
        fx = self.facts("SOFR.csv")
        self.assertTrue(fx["available"])
        self.assertEqual((fx["latest"]["rc"], fx["latest"]["requests"][0]["cls"], fx["latest"]["file"]["status"]),
                         (1, "FAIL_TRANSIENT", "SIN_RESULTADO_PARA_ESTE_FICHERO"))
        self.assertTrue(fx["latest"]["errors"])

    def test_partial_failure_then_recovery(self):
        body = b"DATE,OPEN,HIGH,LOW,CLOSE,VOLUME\n20260923,4,4,4,4,0\n"
        self.ingest("fetch_floor_spreads", "2026-09-24T12:00Z", fail="FLOOR_CAD: HTTP 503",
                    publish={"FLOOR_USD.csv": body})
        self.assertEqual(self.facts("FLOOR_USD.csv")["latest"]["file"]["status"], "PUBLISH")
        self.assertEqual(self.facts("FLOOR_CAD.csv")["latest"]["file"]["status"], "SIN_RESULTADO_PARA_ESTE_FICHERO")
        self.assertEqual(self.facts("FLOOR_CAD.csv")["latest"]["rc"], 1)
        self.ingest("fetch_floor_spreads", "2026-09-24T21:40Z", publish={"FLOOR_CAD.csv": body})
        fx = self.facts("FLOOR_CAD.csv")
        self.assertEqual((fx["latest"]["rc"], fx["latest"]["file"]["status"]), (0, "PUBLISH"))
        runs = FRR.TreeSource(self.root).runs_for(OUT["FLOOR_CAD.csv"])
        self.assertEqual([x["rc"] for x in runs], [1, 0])                 # el historial conserva el fallo

    def mac(self, name, finished, fam_files, fetch_rc, errors):
        rec = {"run_id": "mac-" + finished, "executor": "mac-primary", "job": "nzchf-tona",
               "started_utc": finished, "finished_utc": finished,
               "families": {"NZ-B2": {"status": "HELD", "files": fam_files}},
               "fetch_detail": {"nzd": {"rc": fetch_rc, "errors": errors, "files": {}}}, "fetch_status": {"nzd": str(fetch_rc)}}
        with open(os.path.join(self.root, "data", "_ingest", "latest", name), "w") as fh:
            json.dump(rec, fh)

    def test_mac_heartbeat_families_and_fetch_detail(self):
        self.mac("mac-primary__nzchf-tona.json", "2026-09-24T07:01:00Z",
                 {"NZD_BOND_10Y.csv": {"status": "HELD", "held": [{"date": "20260923"}], "src_max": "20260923"}},
                 1, ["HTTP 503 agotado"])
        fx = self.facts("NZD_BOND_10Y.csv")
        self.assertEqual((fx["latest_source"], fx["latest"]["file"]["status"], fx["latest"]["file"]["held"]),
                         ("mac:NZ-B2/nzd", "HELD", 1))
        self.assertEqual((fx["latest"]["rc"], fx["latest"]["errors"]), (1, ["HTTP 503 agotado"]))

    def test_several_pointers_resolved_by_time_not_name(self):
        # TONA la escriben Actions y el Mac: manda el registro más reciente, con procedencia de ambos
        self.ingest("fetch_tona", "2026-09-24T21:40Z", fail="HTTP 403")
        rec = {"run_id": "mac-x", "executor": "a-mac", "job": "nzchf-tona", "started_utc": "2026-09-24T07:00:00Z",
               "finished_utc": "2026-09-24T07:01:00Z",
               "families": {"JP-TONA": {"status": "PUBLISHED", "published": True,
                                        "files": {"TONA.csv": {"status": "PUBLISH", "src_max": "20260924"}}}},
               "fetch_detail": {"tona": {"rc": 0}}, "fetch_status": {"tona": "0"}}
        with open(os.path.join(self.root, "data", "_ingest", "latest", "a-mac__nzchf-tona.json"), "w") as fh:
            json.dump(rec, fh)                                          # nombre alfabéticamente anterior
        fx = self.facts("TONA.csv")
        self.assertEqual(fx["latest_source"], "actions:fetch_tona")
        self.assertEqual(set(fx["by_source"]), {"actions:fetch_tona", "mac:JP-TONA/tona"})

    def test_step_ledger_timeout_is_a_fact(self):
        doc = {"job": "daily", "executor": "actions", "run_id": "999", "written_utc": "2026-09-24T21:50:00Z",
               "steps": [{"name": "real_yields", "status": "TIMEOUT", "rc": 124, "started_utc": "2026-09-24T21:40:00Z"}]}
        with open(os.path.join(self.root, "data", "_ingest", "latest", "actions__job_daily.json"), "w") as fh:
            json.dump(doc, fh)
        fx = self.facts("RY_G8_USD.csv")
        self.assertEqual((fx["latest"]["source"], fx["latest"]["status"]), ("step", "TIMEOUT"))

    def test_outputs_without_execution_record_say_so(self):
        fx = self.facts("USD_FACTOR.json")
        self.assertEqual(fx["available"], False)
        self.assertIn("sin registro de ejecución", fx["reason"])
        for o in OUTPUTS:                                              # toda salida de Actions/Mac tiene su fuente
            if o["rule_id"] in ("SOFR", "ESTR", "SONIA", "TONA", "CORRA", "AONIA", "NZ_B2", "CH_R10", "CH_SARON",
                                "CH_CURVE", "US_BILLS", "EUR_CURVE", "GBP_CURVE", "JPY_CURVE", "AUD_F1", "FLOORS",
                                "BIS_POLICY", "ACM_TP", "EUR_RY", "JPY_RY"):
                self.assertTrue(o["sources"], o["file"])


# ── A1/A2 · salidas agrupadas y derivados ─────────────────────────────────────────────────────────────────────────
class GroupedAndDerived(unittest.TestCase):
    def test_floors_each_output_uses_its_own_calendar(self):
        # 12-oct-2026: festivo en EE. UU. y Canadá, NO en TARGET
        now = T("2026-10-14T01:00Z")
        eur = ev("FLOOR_EUR.csv", now, ["2026-10-09"])
        usd = ev("FLOOR_USD.csv", now, ["2026-10-09"])
        self.assertEqual((eur["state"], eur["missing"]), ("OVERDUE", ["2026-10-12"]))
        self.assertNotIn(usd["state"], FR.LATE_STATES)                 # el festivo de EE. UU. no se hereda…
        self.assertEqual((OUT["FLOOR_USD.csv"]["calendar"], OUT["FLOOR_EUR.csv"]["calendar"],
                          OUT["FLOOR_CAD.csv"]["calendar"]), ("US", "TARGET", "CA"))   # …ni al revés

    def _derived(self, have, driver_max, evidence=None):
        return ev("ACM_G8_NZD.csv", T("2026-09-24T12:00Z"), have,
                  input_max_at=lambda f, t: D(driver_max), evidence=evidence)

    def test_derived_behind_inputs_and_version_uncertainty(self):
        # t347u, orden expresa Sander 23-nov: derivadas con procedencia
        # 1) sin procedencia → INPUT_VERSION_UNKNOWN se mantiene
        r = self._derived(["2026-09-23"], "2026-09-23")
        self.assertEqual(r["state"], "CURRENT")
        self.assertIn("INPUT_VERSION_UNKNOWN", r["flags"])            # nunca «al día» sin declarar la incertidumbre
        # 2) alguna entrada más nueva → BEHIND_INPUTS se mantiene
        r = self._derived(["2026-09-22"], "2026-09-23")
        self.assertEqual((r["state"], r["missing"]), ("BEHIND_INPUTS", ["2026-09-23"]))
        # 3) procedencia completa, generado después de la entrada más reciente
        #    → peor estado de las entradas, fecha = última sesión común
        inputs = [x for x in OUT["ACM_G8_NZD.csv"]["inputs"].split(";") if x]
        prov = {"generated_utc": "2026-09-24T11:00:00Z",
                "inputs": {f: {"sha": "sha-" + f, "date": "2026-09-23"} for f in inputs}}
        shas = {f: "sha-" + f for f in inputs}
        dates = {f: D("2026-09-23") for f in inputs}
        obs = {f: {D("2026-09-22"), D("2026-09-23")} for f in inputs}
        r = ev("ACM_G8_NZD.csv", T("2026-09-24T12:00Z"), ["2026-09-23"],
               input_max_at=lambda f, t: D("2026-09-23"),
               provenance=prov, input_states={f: "CURRENT" for f in inputs},
               input_shas=shas, input_dates=dates, input_obs=obs)
        self.assertEqual(r["state"], "CURRENT")
        self.assertEqual(r["expected_obs"], "2026-09-23")
        self.assertEqual(r["last_common_session"], "2026-09-23")
        self.assertNotIn("INPUT_VERSION_UNKNOWN", r["flags"])
        # el estado es el peor de las entradas
        states = {f: "CURRENT" for f in inputs}
        states[inputs[0]] = "OVERDUE"
        r = ev("ACM_G8_NZD.csv", T("2026-09-24T12:00Z"), ["2026-09-23"],
               input_max_at=lambda f, t: D("2026-09-23"),
               provenance=prov, input_states=states,
               input_shas=shas, input_dates=dates, input_obs=obs)
        self.assertEqual(r["state"], "OVERDUE")
        self.assertNotIn("INPUT_VERSION_UNKNOWN", r["flags"])
        # entrada más nueva que la procedencia (sha distinto) → BEHIND_INPUTS
        shas_new = dict(shas, **{inputs[0]: "sha-NUEVA"})
        r = ev("ACM_G8_NZD.csv", T("2026-09-24T12:00Z"), ["2026-09-23"],
               input_max_at=lambda f, t: D("2026-09-23"),
               provenance=prov, input_states={f: "CURRENT" for f in inputs},
               input_shas=shas_new, input_dates=dates, input_obs=obs)
        self.assertEqual(r["state"], "BEHIND_INPUTS")

    # C3-3 · observada ≠ aceptada ≠ publicada ≠ consumida
    REV = {"query_utc": "2026-09-24T07:00:00Z", "ok": True, "wrote": True,
           "obs": [{"date": "2026-09-23", "kind": "revision", "accepted": True, "version": "b"}]}

    def derived(self, rev, written_at=None, out_records=None):
        evd = {"NZD_BOND_10Y.csv": [rev]}
        if out_records is not None:
            evd["ACM_G8_NZD.csv"] = out_records
        return ev("ACM_G8_NZD.csv", T("2026-09-24T12:00Z"), ["2026-09-23"],
                  input_max_at=lambda f, t: D("2026-09-23"), evidence=evd, written_at=written_at)

    def test_published_revision_after_write_is_not_current_nor_agreement(self):
        r = self.derived(self.REV, written_at=T("2026-09-23T22:00Z"))
        self.assertEqual((r["state"], r["revision_order"]), ("INPUT_REVISED", "posterior"))
        self.assertIn("INPUTS_REVISED_AFTER", r["flags"])
        cmp_ = FRR.compare({"outputs": [r], "at_utc": "x"}, {"ACM_G8_NZD.csv": [("NZD_ACM", "LIVE")]})
        self.assertEqual(cmp_["rows"][0]["kind"], "NUEVO_MAS_ESTRICTO")

    def test_write_time_from_output_evidence_when_git_is_missing(self):
        r = self.derived(self.REV, out_records=[{"query_utc": "2026-09-23T22:00:00Z", "wrote": True}])
        self.assertEqual((r["state"], r["written_at_source"]), ("INPUT_REVISED", "evidencia de la salida"))

    def test_held_revision_is_visible_but_does_not_change_the_input(self):
        rev = dict(self.REV, wrote=False, obs=[dict(self.REV["obs"][0], accepted=False)])
        r = self.derived(rev, written_at=T("2026-09-23T22:00Z"))
        self.assertEqual(r["state"], "CURRENT")
        self.assertIn("INPUT_REVISION_HELD", r["flags"])
        self.assertNotIn("INPUTS_REVISED_AFTER", r["flags"])
        self.assertEqual(r["held_input_revisions"][0]["date"], "2026-09-23")

    def test_unknown_write_time_is_declared_not_assumed(self):
        r = self.derived(self.REV)
        self.assertEqual((r["state"], r["revision_order"]), ("INPUT_REVISION_UNRESOLVED", "desconocido"))
        self.assertIn("INPUT_REVISION_ORDER_UNKNOWN", r["flags"])

    def test_output_recalculated_after_revision_closes_the_state(self):
        r = self.derived(self.REV, written_at=T("2026-09-24T21:50Z"))
        self.assertEqual((r["state"], r["revisions_consumed"]), ("CURRENT", 1))

    def test_compact_evidence_is_declared_incomplete(self):
        rev = {"query_utc": "2026-09-24T07:00:00Z", "ok": True, "wrote": True, "obs": [], "obs_complete": False,
               "obs_ranges": [{"kind": "revision", "from": "2026-01-02", "to": "2026-09-23", "n": 2500}]}
        r = self.derived(rev, written_at=T("2026-09-23T22:00Z"))
        self.assertEqual(r["state"], "INPUT_REVISED")
        self.assertIn("EVIDENCE_INCOMPLETE", r["flags"])

    # C3R1-2 · una retención confirmada deja de estar activa; otra candidata pendiente sigue visible
    def test_held_then_confirmed_is_not_active_but_history_is_kept(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        shutil.copytree(os.path.join(ROOT, "sources"), os.path.join(root, "sources"))
        os.makedirs(os.path.join(root, "data"))
        with open(os.path.join(root, "data", "X.csv"), "wb") as fh:
            fh.write(b"DATE,CLOSE\n20260922,1\n20260923,1\n")

        def pub(at, body):
            c = ING.Ingest("review", root=root, now=lambda: T(at).timestamp())
            c.requests_log.append({"cls": g8http.OK, "url": "https://example.invalid/x", "status": 200})
            return c.publish("X.csv", body, revision_window=0)
        b = b"DATE,CLOSE\n20260922,2\n20260923,1\n"
        self.assertEqual(pub("2026-09-24T09:00Z", b)["status"], "HELD")
        self.assertTrue(pub("2026-09-24T10:00Z", b).get("written"))           # confirmada por otra descarga
        recs = FRR.TreeSource(root).evidence("X.csv")

        def derived(records, written):
            return ev("ACM_G8_NZD.csv", T("2026-09-24T12:00Z"), ["2026-09-23"],
                      input_max_at=lambda f, t: D("2026-09-23"), evidence={"NZD_BOND_10Y.csv": records},
                      written_at=T(written))
        r = derived(recs, "2026-09-24T11:00Z")
        self.assertEqual((r["state"], r["revisions_consumed"]), ("CURRENT", 1))
        self.assertNotIn("INPUT_REVISION_HELD", r["flags"])
        self.assertEqual([h["status"] for h in r["input_revision_history"]], ["CONFIRMADA"])   # suceso conservado
        # una segunda candidata DISTINTA de la misma fecha, aún pendiente, sigue visible
        self.assertEqual(pub("2026-09-24T11:30Z", b"DATE,CLOSE\n20260922,3\n20260923,1\n")["status"], "HELD")
        r = derived(FRR.TreeSource(root).evidence("X.csv"), "2026-09-24T11:00Z")
        self.assertIn("INPUT_REVISION_HELD", r["flags"])
        self.assertEqual(len(r["held_input_revisions"]), 1)
        self.assertEqual(r["state"], "CURRENT")                              # retenida: no cambia la entrada

    # C3R2-2 · retenciones COMPACTADAS: se tratan como rangos, con aceptación declarada por rango
    def compact_root(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        shutil.copytree(os.path.join(ROOT, "sources"), os.path.join(root, "sources"))
        os.makedirs(os.path.join(root, "data"))
        dates = [(date(2026, 9, 23) - timedelta(days=i)).strftime("%Y%m%d") for i in range(ING.EVIDENCE_MAX_OBS + 1, 0, -1)]

        def body(v):
            return ("DATE,CLOSE\n" + "".join(d + ",%s\n" % v for d in dates) + "20260923,1\n").encode()
        with open(os.path.join(root, "data", "X.csv"), "wb") as fh:
            fh.write(body(1))

        def pub(at, v):
            c = ING.Ingest("review", root=root, now=lambda: T(at).timestamp())
            c.requests_log.append({"cls": g8http.OK, "url": "https://example.invalid/x", "status": 200})
            return c.publish("X.csv", body(v), revision_window=0)
        return root, pub

    def derived_at(self, records):
        return ev("ACM_G8_NZD.csv", T("2026-09-24T12:00Z"), ["2026-09-23"], input_max_at=lambda f, t: D("2026-09-23"),
                  evidence={"NZD_BOND_10Y.csv": records}, written_at=T("2026-09-24T11:00Z"))

    def test_compacted_hold_confirmed_by_same_batch_is_not_active(self):
        root, pub = self.compact_root()
        self.assertEqual(pub("2026-09-24T09:00Z", 2)["status"], "HELD")          # límite REAL: se compacta
        self.assertTrue(pub("2026-09-24T10:00Z", 2).get("written"))              # confirmación del mismo lote
        recs = FRR.TreeSource(root).evidence("X.csv")
        self.assertEqual([(r["obs_complete"], [g["accepted"] for g in r["obs_ranges"]]) for r in recs],
                         [(False, [False]), (False, [True])])
        r = self.derived_at(recs)
        self.assertEqual(r["state"], "CURRENT")
        self.assertNotIn("INPUT_REVISION_HELD", r["flags"])
        self.assertEqual([h["status"] for h in r["input_revision_history"]], ["CONFIRMADA_O_SUSTITUIDA_SIN_VERSION"])
        self.assertIn("EVIDENCE_INCOMPLETE", r["flags"])                          # el aviso se conserva
        # una candidata compactada DISTINTA, posterior y pendiente, sigue activa
        self.assertEqual(pub("2026-09-24T11:30Z", 3)["status"], "HELD")
        r = self.derived_at(FRR.TreeSource(root).evidence("X.csv"))
        self.assertIn("INPUT_REVISION_HELD", r["flags"])
        self.assertEqual(len(r["held_input_revisions"]), 1)

    # C3R3-1 · estar entre los extremos de un rango no basta: la fecha omitida por la fuente no se da por resuelta
    def test_date_omitted_from_confirming_download_stays_held(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        shutil.copytree(os.path.join(ROOT, "sources"), os.path.join(root, "sources"))
        os.makedirs(os.path.join(root, "data"))
        dates = [(date(2026, 9, 23) - timedelta(days=i)).strftime("%Y%m%d") for i in range(ING.EVIDENCE_MAX_OBS + 2, 0, -1)]
        target = dates[1000]

        def body(rows):
            return ("DATE,CLOSE\n" + "".join("%s,%s\n" % r for r in rows) + "20260923,1\n").encode()
        with open(os.path.join(root, "data", "X.csv"), "wb") as fh:
            fh.write(body([(d, 1) for d in dates]))
        seq = [("2026-09-24T08:00Z", body([(d, 2 if d == target else 1) for d in dates])),     # revisión aislada
               ("2026-09-24T09:00Z", body([(d, 2) for d in dates if d != target])),            # la fuente OMITE target
               ("2026-09-24T10:00Z", body([(d, 2) for d in dates if d != target]))]            # confirmación del resto
        reps = []
        for at, b in seq:
            c = ING.Ingest("review", root=root, now=lambda at=at: T(at).timestamp())
            c.requests_log.append({"cls": g8http.OK, "url": "https://example.invalid/x", "status": 200})
            reps.append(c.publish("X.csv", b, revision_window=0))
        self.assertEqual([r["status"] for r in reps], ["HELD", "HELD", "PUBLISH"])
        # verdad de referencia: CSV y cuarentena reales
        with open(os.path.join(root, "data", "X.csv")) as fh:
            self.assertIn(target + ",1\n", fh.read())
        with open(os.path.join(root, "data", "_ingest", "quarantine", "X.csv.json")) as fh:
            self.assertEqual([c["status"] for c in json.load(fh)["candidates"].values() if c["date"] == target],
                             ["PENDING"])
        recs = FRR.TreeSource(root).evidence("X.csv")
        tiso = "%s-%s-%s" % (target[:4], target[4:6], target[6:])
        for g in recs[-1]["obs_ranges"]:                                  # ningún rango «cruza» la fecha omitida
            self.assertTrue(g["gapless"])
            self.assertFalse(g["from"] <= tiso <= g["to"], g)
        r = self.derived_at(recs)
        self.assertIn("INPUT_REVISION_HELD", r["flags"])                  # F3 coincide con CSV y cuarentena
        self.assertIn(tiso, [h.get("date") for h in r["held_input_revisions"]])
        self.assertNotIn(tiso, [h.get("date") for h in r.get("input_revision_history", [])])
        self.assertEqual({h["status"] for h in r["input_revision_history"]}, {"CONFIRMADA_O_SUSTITUIDA_SIN_VERSION"})

    def test_accepted_range_without_continuity_guarantee_never_closes(self):
        cand = {"query_utc": "2026-09-24T08:00:00Z", "ok": True, "wrote": False,
                "obs": [{"date": "2023-12-26", "kind": "revision", "accepted": False, "version": "b"}]}
        rng_held = {"query_utc": "2026-09-24T08:30:00Z", "ok": True, "wrote": False, "obs": [], "obs_complete": False,
                    "obs_ranges": [{"kind": "revision", "accepted": False, "from": "2022-01-03", "to": "2022-06-30",
                                    "n": 130, "gapless": True}]}
        legacy = {"query_utc": "2026-09-24T09:00:00Z", "ok": True, "wrote": True, "obs": [], "obs_complete": False,
                  "obs_ranges": [{"kind": "revision", "accepted": True, "from": "2021-01-01", "to": "2026-09-22",
                                  "n": 2001}]}                          # sin gapless (formato anterior)
        r = self.derived_at([cand, rng_held, legacy])
        self.assertNotIn("INPUT_REVISION_HELD", r["flags"])              # no se afirma activa…
        self.assertIn("INPUT_REVISION_HELD_UNCERTAIN", r["flags"])      # …ni resuelta: incierta
        self.assertEqual(sorted(str(u.get("date") or u.get("dates")) for u in r["uncertain_input_revisions"]),
                         sorted(["2023-12-26", "['2022-01-03', '2022-06-30']"]))
        self.assertFalse(r.get("input_revision_history"))

    def test_partial_write_does_not_close_the_whole_range(self):
        held = {"query_utc": "2026-09-24T09:00:00Z", "ok": True, "wrote": False, "obs": [], "obs_complete": False,
                "obs_ranges": [{"kind": "revision", "accepted": False, "from": "2021-01-01", "to": "2026-09-22", "n": 2500}]}
        partial = {"query_utc": "2026-09-24T10:00:00Z", "ok": True, "wrote": True, "obs": [], "obs_complete": False,
                   "obs_ranges": [{"kind": "revision", "accepted": True, "from": "2021-01-01", "to": "2024-12-31", "n": 1200},
                                  {"kind": "revision", "accepted": False, "from": "2025-01-02", "to": "2026-09-22", "n": 1300}]}
        r = self.derived_at([held, partial])
        # el rango original ni se cierra ni se afirma activo: queda INCIERTO…
        self.assertIn("INPUT_REVISION_HELD_UNCERTAIN", r["flags"])
        self.assertEqual((r["uncertain_input_revisions"][0]["status"], r["uncertain_input_revisions"][0]["dates"]),
                         ("INCIERTA", ["2021-01-01", "2026-09-22"]))
        # …y la parte que la propia escritura parcial declara aún retenida sí es una retención activa
        self.assertIn("INPUT_REVISION_HELD", r["flags"])
        self.assertEqual([h["dates"] for h in r["held_input_revisions"]], [["2025-01-02", "2026-09-22"]])

    def test_legacy_range_without_acceptance_is_uncertain(self):
        held = {"query_utc": "2026-09-24T09:00:00Z", "ok": True, "wrote": False, "obs": [], "obs_complete": False,
                "obs_ranges": [{"kind": "revision", "accepted": False, "from": "2021-01-01", "to": "2026-09-22", "n": 2500}]}
        legacy = {"query_utc": "2026-09-24T10:00:00Z", "ok": True, "wrote": True, "obs": [], "obs_complete": False,
                  "obs_ranges": [{"kind": "revision", "from": "2021-01-01", "to": "2026-09-22", "n": 2500}]}
        r = self.derived_at([held, legacy])
        self.assertIn("INPUT_REVISION_HELD_UNCERTAIN", r["flags"])
        self.assertNotIn("INPUT_REVISION_HELD", r["flags"])

    def test_derived_uses_driving_inputs(self):
        o = OUT["ACM_G8_CHF.csv"]
        self.assertEqual(o["drivers"], "CHF_NOM_10Y.csv")              # la curva mensual no fija la fecha exigible
        seen = []

        def ima(f, t):
            seen.append(f)
            return D("2026-09-23") if f == "CHF_NOM_10Y.csv" else D("2026-08-31")
        r = ev("ACM_G8_CHF.csv", T("2026-09-24T12:00Z"), ["2026-09-22"], input_max_at=ima)
        self.assertEqual((r["state"], set(seen)), ("BEHIND_INPUTS", {"CHF_NOM_10Y.csv"}))


# ── A5 · T23 cambios de hora por zona IANA y cruces de día ──────────────────────────────────────────────────────
class DST(unittest.TestCase):
    ZONES = ["Pacific/Auckland", "Australia/Sydney", "Europe/Berlin", "Europe/London", "Europe/Zurich",
             "America/New_York", "America/Toronto", "Asia/Tokyo"]

    @staticmethod
    def transitions(zone, year=2026):
        tz, out = ZoneInfo(zone), []
        t = datetime(year, 1, 1, tzinfo=UTC)
        prev = t.astimezone(tz).utcoffset()
        while t.year == year:
            t += timedelta(hours=1)
            o = t.astimezone(tz).utcoffset()
            if o != prev:
                out.append((t.astimezone(tz).date(), prev, o))
                prev = o
        return out

    def test_transition_dates_come_from_zoneinfo(self):
        nz = [d for d, _, _ in self.transitions("Pacific/Auckland")]
        self.assertEqual(nz, [date(2026, 4, 5), date(2026, 9, 27)])      # NZ: septiembre, no octubre
        self.assertEqual([d for d, _, _ in self.transitions("Australia/Sydney")], [date(2026, 4, 5), date(2026, 10, 4)])
        self.assertEqual(self.transitions("Asia/Tokyo"), [])

    def test_due_keeps_local_hour_across_every_transition(self):
        for zone in self.ZONES:
            for day, before, after in self.transitions(zone):
                rule = {"rule_id": "X", "calendar": "", "timezone": zone, "pub_local": "09:00", "pub_offset_bd": "0",
                        "frequency": "daily", "status": "PROVISIONAL"}
                param = {"model": "bd_offset", "g_min": "60"}
                a = day - timedelta(days=7)
                while a.weekday() >= 5:
                    a -= timedelta(days=1)
                b = day + timedelta(days=7)
                while b.weekday() >= 5:
                    b += timedelta(days=1)
                due = {}
                for d in (a, b):
                    pubs = FR.publications(rule, param, "", zone, CALS, datetime.combine(
                        d + timedelta(days=1), datetime.min.time(), tzinfo=ZoneInfo(zone)).astimezone(UTC))
                    due[d] = [x for x in pubs if x[0] == d][0][1]
                    self.assertEqual(due[d].astimezone(ZoneInfo(zone)).strftime("%H:%M"), "09:00", (zone, d))
                # la hora UTC se desplaza exactamente lo que cambia el desfase de la zona
                mins = lambda t: t.hour * 60 + t.minute                                   # noqa: E731
                self.assertEqual((mins(due[a]) - mins(due[b])) % 1440,
                                 int((after - before).total_seconds() // 60) % 1440, (zone, day))
                self.assertNotEqual(mins(due[a]), mins(due[b]), (zone, day))

    def test_utc_day_crossing_tona(self):
        pubs = FR.publications(RULES["TONA"], PARAMS["TONA"], "JP", "Asia/Tokyo", CALS, T("2026-09-24T00:30Z"))
        d, due, exig = pubs[0]
        self.assertEqual((d, due), (date(2026, 9, 17), datetime(2026, 9, 23, 23, 50, tzinfo=UTC)))   # 08:50 JST del 24


# ── A5 · T24 y ciclos semanales/mensuales durante un año ─────────────────────────────────────────────────────────
class Cycles(unittest.TestCase):
    def test_weekly_publication_on_holiday_moves_to_next_business_day(self):
        # vie 25-dic-2026 y lun 28 (Boxing Day observado) festivos en AU → la tabla semanal F2 se espera el martes
        # 29 a las 14:00 de Sídney (supuesto provisional documentado); los datos siguen anclados al viernes NOMINAL:
        # hasta el miércoles 23 (no el 24, que daría falsos atrasos)
        pubs = FR.publications(RULES["AUD_F2"], PARAMS["AUD_F2"], "AU", "Australia/Sydney", CALS, T("2026-12-29T06:00Z"))
        d, due, _ = pubs[0]
        self.assertEqual(due.astimezone(ZoneInfo("Australia/Sydney")).strftime("%Y-%m-%d %H:%M"), "2026-12-29 14:00")
        self.assertEqual(d, date(2026, 12, 23))
        dues = [x[1].astimezone(ZoneInfo("Australia/Sydney")).date() for x in pubs]
        self.assertNotIn(date(2026, 12, 25), dues)
        self.assertNotIn(date(2026, 12, 28), dues)

    def test_ch_curve_first_business_day_is_holiday(self):
        pubs = FR.publications(RULES["CH_CURVE"], PARAMS["CH_CURVE"], "CH", "Europe/Zurich", CALS, T("2027-01-05T00:00Z"))
        self.assertEqual(pubs[0][:2], (date(2026, 12, 30), datetime(2027, 1, 4, 13, 30, tzinfo=UTC)))
        # el 1-ene (festivo) no se espera nada nuevo: con noviembre publicado no hay atraso
        self.assertNotIn(ev("CHF_SPOT_1Y.csv", T("2027-01-01T18:00Z"), ["2026-11-30"])["state"], FR.LATE_STATES)

    def _simulate(self, file, start, end, skip=None):
        """Fuente puntual: cada publicación llega exactamente a su hora esperada (salvo `skip`, que nunca llega)."""
        o = OUT[file]
        rule, param = RULES[o["rule_id"]], PARAMS[o["rule_id"]]
        cal, tz = o["calendar"] or rule["calendar"], o["timezone"] or rule["timezone"]
        states, allpubs, t = [], set(), start
        while t <= end:
            pubs = FR.publications(rule, param, cal, tz, CALS, t)
            allpubs.update(pubs)
            arrived = [d for d, due, _ in pubs if due <= t and d != skip]
            have = {max(arrived)} if arrived else {date(2000, 1, 1)}
            states.append((t, FR.evaluate(o, rule, param, CALS, t, have)))
            t += timedelta(hours=6)
        return states, sorted(allpubs, key=lambda x: x[1])

    def test_year_of_on_time_publications_never_late(self):
        for f in ("CHF_SPOT_1Y.csv", "RY_G8_AUD.csv", "pos_g8_cot.json", "ESTR.csv", "US_BILL_3M.csv"):
            states, _ = self._simulate(f, T("2026-10-01T00:00Z"), T("2027-09-30T00:00Z"))
            late = [(t, r["state"]) for t, r in states if r["state"] in FR.LATE_STATES]
            self.assertEqual(late, [], f)

    def test_one_missing_publication_overdue_then_stale(self):
        for f in ("CHF_SPOT_1Y.csv", "RY_G8_AUD.csv"):
            _, pubs = self._simulate(f, T("2027-03-01T00:00Z"), T("2027-03-31T00:00Z"))
            skip = [p for p in pubs if p[1] > T("2026-12-01T00:00Z")][0]
            nxt = [p for p in pubs if p[1] > skip[1]][0]
            states, _ = self._simulate(f, skip[2] - timedelta(hours=12), nxt[2] + timedelta(hours=12), skip=skip[0])
            for t, r in states:
                if t < skip[2]:
                    self.assertNotIn(r["state"], FR.LATE_STATES, (f, t))
                elif t < nxt[2]:
                    self.assertEqual((r["state"], r["missing"]), ("OVERDUE", [skip[0].isoformat()]), (f, t))
            # tras la siguiente publicación exigible el hueco sigue ahí (la siguiente llegó: have > skip) → CURRENT
            # solo si la fuente trae la nueva; con la nueva también ausente, STALE:
            o = OUT[f]
            r = FR.evaluate(o, RULES[o["rule_id"]], PARAMS[o["rule_id"]], CALS, nxt[2] + timedelta(hours=1),
                            {max(d for d, due, _ in pubs if due < skip[1])})
            self.assertEqual(r["state"], "STALE", f)


# ── A1/A2/A3 · historial de evidencia desde Ingest.publish ──────────────────────────────────────────────────────
class Evidence(unittest.TestCase):
    CSV = b"DATE,NOM10,REAL10,BE10\n20260922,2.5,1.0,1.5\n20260923,2.6,1.1,1.5\n"

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        shutil.copytree(os.path.join(ROOT, "sources"), os.path.join(self.root, "sources"))
        os.makedirs(os.path.join(self.root, "data"))
        with open(os.path.join(self.root, "data", "X.csv"), "wb") as fh:
            fh.write(self.CSV)

    def ctx(self, lm="Wed, 23 Sep 2026 20:00:00 GMT"):
        c = ING.Ingest("f3test", root=self.root, now=lambda: T("2026-09-24T07:00Z").timestamp())
        c.requests_log.append({"cls": g8http.OK, "url": "https://example.invalid/x", "status": 200,
                               "date_header": "Thu, 24 Sep 2026 07:00:00 GMT", "last_modified": lm})
        return c

    def lines(self):
        with open(os.path.join(self.root, "data", "_ingest", "evidence", "X.csv.jsonl"), encoding="utf-8") as fh:
            return [json.loads(x) for x in fh]

    def test_same_date_revision_of_other_measure_is_new_evidence(self):
        c = self.ctx()
        data = self.CSV.replace(b"20260923,2.6,1.1,1.5", b"20260923,2.6,1.2,1.4")
        c.publish("X.csv", data, revision_window=1, measures=("NOM10", "REAL10", "BE10"))
        (line,) = self.lines()
        (o,) = line["obs"]
        self.assertEqual((o["date"], o["kind"]), ("2026-09-23", "revision"))
        self.assertNotEqual(o["version"], o["previous_version"])

    def test_rereading_same_download_does_not_duplicate(self):
        c = self.ctx()
        c.publish("X.csv", self.CSV + b"20260924,2.7,1.1,1.6\n")
        c.publish("X.csv", self.CSV + b"20260924,2.7,1.1,1.6\n")      # mismo run y mismos bytes = mismo download_id
        self.assertEqual(len(self.lines()), 1)
        self.assertEqual(self.lines()[0]["obs"][0]["kind"], "new")

    def test_last_modified_is_metadata_not_publication(self):
        self.ctx().publish("X.csv", self.CSV + b"20260924,2.7,1.1,1.6\n")
        (line,) = self.lines()
        self.assertEqual(line["responses"][0]["last_modified"], "Wed, 23 Sep 2026 20:00:00 GMT")
        self.assertIn("no son la hora de publicación", line["responses"][0]["meaning"])
        self.assertNotIn("declared_pub_utc", json.dumps(line))

    def test_failed_download_leaves_no_evidence(self):
        c = ING.Ingest("f3test", root=self.root, now=lambda: T("2026-09-24T07:00Z").timestamp())
        c.requests_log.append({"cls": "FAIL_TRANSIENT", "url": "https://example.invalid/x", "status": 503})
        c.publish("X.csv", self.CSV)
        self.assertFalse(os.path.exists(os.path.join(self.root, "data", "_ingest", "evidence", "X.csv.jsonl")))

    # C3-4 · evidencia por fecha y versión, sin recorte, e intervalos por versión
    def publish_at(self, at, body, **kw):
        c = ING.Ingest("f3test", root=self.root, now=lambda: T(at).timestamp())
        c.requests_log.append({"cls": g8http.OK, "url": "https://example.invalid/x", "status": 200})
        return c.publish("X.csv", body, **kw)

    def test_first_download_records_every_date(self):
        os.remove(os.path.join(self.root, "data", "X.csv"))
        self.publish_at("2026-09-24T09:00Z", self.CSV)
        (line,) = self.lines()
        self.assertEqual([(o["date"], o["kind"]) for o in line["obs"]], [("2026-09-22", "new"), ("2026-09-23", "new")])
        self.assertTrue(line["obs_complete"])

    def test_noop_records_query_without_changes(self):
        self.publish_at("2026-09-24T09:00Z", self.CSV)
        (line,) = self.lines()
        self.assertEqual((line["obs"], line["status"], line["src_max"]), ([], "NOOP", "2026-09-23"))

    def test_more_than_fifty_revisions_all_kept(self):
        dates = [(date(2026, 7, 1) + timedelta(days=i)).strftime("%Y%m%d") for i in range(60)]
        with open(os.path.join(self.root, "data", "Y.csv"), "w") as fh:
            fh.write("DATE,CLOSE\n" + "".join(d + ",1\n" for d in dates))
        c = ING.Ingest("f3test", root=self.root, now=lambda: T("2026-09-24T10:00Z").timestamp())
        c.requests_log.append({"cls": g8http.OK, "url": "https://example.invalid/y", "status": 200})
        c.publish("Y.csv", ("DATE,CLOSE\n" + "".join(d + ",2\n" for d in dates)).encode(), revision_window=100)
        with open(os.path.join(self.root, "data", "_ingest", "evidence", "Y.csv.jsonl")) as fh:
            (line,) = [json.loads(x) for x in fh]
        self.assertEqual(len(line["obs"]), 60)
        self.assertIn("2026-07-01", {o["date"] for o in line["obs"]})
        self.assertEqual((line["obs_truncated"], line["obs_complete"]), (False, True))

    def test_above_limit_ranges_cover_every_date_and_are_declared(self):
        with mock.patch.object(ING, "EVIDENCE_MAX_OBS", 5):
            dates = [(date(2026, 7, 1) + timedelta(days=i)).strftime("%Y%m%d") for i in range(8)]
            with open(os.path.join(self.root, "data", "Y.csv"), "w") as fh:
                fh.write("DATE,CLOSE\n" + "".join(d + ",1\n" for d in dates))
            c = ING.Ingest("f3test", root=self.root, now=lambda: T("2026-09-24T10:00Z").timestamp())
            c.requests_log.append({"cls": g8http.OK, "url": "https://example.invalid/y", "status": 200})
            c.publish("Y.csv", ("DATE,CLOSE\n" + "".join(d + ",2\n" for d in dates)).encode(), revision_window=100)
        with open(os.path.join(self.root, "data", "_ingest", "evidence", "Y.csv.jsonl")) as fh:
            (line,) = [json.loads(x) for x in fh]
        self.assertEqual((line["obs_complete"], line["obs_count"]), (False, 8))
        self.assertEqual(sum(r["n"] for r in line["obs_ranges"]), 8)
        a = FR.availability([line], "2026-07-03")
        self.assertIn("sin versión por fecha", a["limitation"])

    def test_same_date_revision_has_its_own_interval(self):
        new = self.CSV.replace(b"20260923,2.6,1.1,1.5", b"20260923,2.6,1.2,1.4")
        m = ("NOM10", "REAL10", "BE10")
        self.publish_at("2026-09-24T09:00Z", self.CSV, revision_window=1, measures=m)
        self.publish_at("2026-09-24T10:00Z", new, revision_window=1, measures=m)
        recs = self.lines()
        b = recs[1]["obs"][0]["version"]
        a = FR.availability(recs, "2026-09-23", version=b)
        self.assertEqual((a["lower_bound"], a["upper_bound"]), ("2026-09-24T09:00:00Z", "2026-09-24T10:00:00Z"))
        first = FR.availability(recs, "2026-09-23", version=recs[1]["obs"][0]["previous_version"])
        self.assertEqual((first["lower_bound"], first["upper_bound"]), (None, "2026-09-24T09:00:00Z"))   # extremo ausente
        self.assertEqual(FR.availability(recs, "2026-09-23")["version"], b)      # por defecto: la versión más reciente

    def test_return_to_previous_version_is_a_new_episode(self):
        new = self.CSV.replace(b"20260923,2.6,1.1,1.5", b"20260923,2.6,1.2,1.4")
        m = ("NOM10", "REAL10", "BE10")
        self.publish_at("2026-09-24T09:00Z", new, revision_window=1, measures=m)     # A → B (publicada)
        self.publish_at("2026-09-24T10:00Z", self.CSV, revision_window=1, measures=m)  # B → A de nuevo
        recs = self.lines()
        va, vb = recs[1]["obs"][0]["version"], recs[0]["obs"][0]["version"]
        self.assertEqual(recs[1]["obs"][0]["previous_version"], vb)
        self.assertEqual(recs[0]["obs"][0]["previous_version"], va)       # A ya existía antes (no observada en consulta)
        eps = FR.availability(recs, "2026-09-23", version=va)
        self.assertEqual([e["version"] for e in eps["episodes"]], [vb, va])  # solo episodios OBSERVADOS
        self.assertEqual((eps["lower_bound"], eps["upper_bound"]), ("2026-09-24T09:00:00Z", "2026-09-24T10:00:00Z"))

    # C3R1-3 · tras una revisión compactada publicada, la versión anterior deja de ser conocida (límite REAL)
    def test_compacted_revision_invalidates_known_version(self):
        dates = [(date(2020, 1, 1) + timedelta(days=i)).strftime("%Y%m%d") for i in range(ING.EVIDENCE_MAX_OBS + 1)]

        def body(v):
            return ("DATE,CLOSE\n" + "".join(d + "," + str(v) + "\n" for d in dates)).encode()
        with open(os.path.join(self.root, "data", "Z.csv"), "wb") as fh:
            fh.write(body(1))

        def pub(at, data):
            c = ING.Ingest("f3test", root=self.root, now=lambda: T(at).timestamp())
            c.requests_log.append({"cls": g8http.OK, "url": "https://example.invalid/z", "status": 200})
            c.publish("Z.csv", data, revision_window=10000)
        pub("2026-09-24T09:00Z", body(1).replace(b"20200101,1\n", b"20200101,1.5\n"))   # versión 1,5 individual
        pub("2026-09-24T10:00Z", body(2))                                                 # 2001 revisiones: compacta
        pub("2026-09-24T11:00Z", body(2))                                                 # sin cambios
        with open(os.path.join(self.root, "data", "_ingest", "evidence", "Z.csv.jsonl")) as fh:
            recs = [json.loads(x) for x in fh]
        self.assertEqual([r["obs_complete"] for r in recs], [True, False, True])
        a = FR.availability(recs, "2020-01-01")
        v15 = recs[0]["obs"][0]["version"]
        self.assertIsNone(a["version"])                                   # la versión actual es desconocida…
        self.assertFalse(a["episodes"][-1]["version_known"])
        self.assertNotEqual(a["episodes"][-1]["version"], v15)             # …nunca la antigua como conocida
        self.assertEqual((a["episodes"][0]["version"], a["episodes"][0]["upper_bound"]),
                         (v15, "2026-09-24T09:00:00Z"))                    # el episodio demostrado se conserva
        self.assertIn("sin versión por fecha", a["limitation"])

    def test_held_compacted_range_keeps_known_published_version(self):
        a = {"ok": True, "query_utc": "2026-09-24T09:00:00Z", "src_max": "2026-09-23", "wrote": True,
             "obs": [{"date": "2026-09-01", "version": "A", "kind": "new", "accepted": True}]}
        held = {"ok": True, "query_utc": "2026-09-24T10:00:00Z", "src_max": "2026-09-23", "wrote": False, "obs": [],
                "obs_complete": False,
                "obs_ranges": [{"kind": "revision", "accepted": False, "from": "2026-01-01", "to": "2026-09-22", "n": 2100}]}
        noop = {"ok": True, "query_utc": "2026-09-24T11:00:00Z", "src_max": "2026-09-23", "wrote": False, "obs": []}
        av = FR.availability([a, held, noop], "2026-09-01")
        # la revisión compactada NO se publicó: lo publicado sigue siendo A
        self.assertEqual([e["version"] for e in av["episodes"]], ["A", "A"])

    def test_availability_interval_ignores_failed_queries(self):
        recs = [{"ok": True, "query_utc": "2026-09-22T21:30:00Z", "src_max": "2026-09-21"},
                {"ok": False, "query_utc": "2026-09-23T06:00:00Z"},
                {"ok": True, "query_utc": "2026-09-23T13:17:00Z", "src_max": "2026-09-22"}]
        a = FR.availability(recs, "2026-09-22")
        self.assertEqual((a["lower_bound"], a["upper_bound"]), ("2026-09-22T21:30:00Z", "2026-09-23T13:17:00Z"))
        a = FR.availability(recs[2:], "2026-09-22")
        self.assertEqual((a["lower_bound"], a["upper_bound"]), (None, "2026-09-23T13:17:00Z"))   # extremo ausente
        self.assertIn("endpoint consultado", a["scope"])


# ── A1.3 · correspondencia completa ─────────────────────────────────────────────────────────────────────────────
class Mapping(unittest.TestCase):
    def test_outputs_match_rules_one_to_one_and_params_exist(self):
        files = [f for r in RULES.values() for f in filter(None, r["files"].split(";"))]
        self.assertEqual(sorted(files), sorted(OUT))
        self.assertEqual(len(files), len(set(files)))
        self.assertEqual(set(RULES), set(PARAMS))
        for o in OUTPUTS:
            self.assertEqual(o["rule_id"], [k for k, r in RULES.items() if o["file"] in r["files"].split(";")][0])

    def test_every_data_file_has_an_output_or_a_documented_exclusion(self):
        files = {os.path.relpath(p, os.path.join(ROOT, "data"))
                 for p in glob.glob(os.path.join(ROOT, "data", "*.csv")) + glob.glob(os.path.join(ROOT, "data", "*.json"))}
        # BOOK_RISK: derivado del libro. Los tres SHADOW de B2 no son serie de frescura.
        extra = {"BOOK_RISK.json", "MFV_G8_XAU_daily_shadow.csv", "MFV_G8_XAG_daily_shadow.csv", "MFV_G8_shadow_state.json",
                 "ACM_G8_NZD_phi_shadow.json", "CB_EVENT_48H_shadow.json", "CME_OPTIONS_C1_shadow.json", "CME_FXVOL_shadow.json",
                 "CHF_NOWCAST_shadow.json", "CHF_SPOT_2Y_daily_shadow.csv", "CHF_SPOT_5Y_daily_shadow.csv",
                 "S01B_shadow_a3.json",
                 "argos_rates.json",  # FLUJOS-01 Sander 12-nov-2026: derivado del render, sin regla de frescura nueva
                 # pasada 18-dic-2026: columnas opcionales del mismo libro B2 (t647u/t694u) y filters_size (t656u), sin regla de frescura propia
                 "NZD_OCR_RBNZ.csv", "NZD_ODR_RBNZ.csv", "NZD_ORRF_RBNZ.csv",
                 "NZD_SWAP_1Y.csv", "NZD_SWAP_2Y.csv", "NZD_SWAP_10Y.csv", "NZD_SWAP_2_10_BPS.csv",
                 "filters_size.csv"}
        # t336u, orden expresa Sander 22-nov: SWPT.csv sale del extra; ya tiene regla semanal propia
        self.assertEqual(sorted(files - set(OUT) - extra), [])

    def test_registry_feeds_map_to_outputs(self):
        with open(os.path.join(ROOT, "sources", "registry.csv"), encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if r["status"].startswith("EXISTS") and r["primary_access"].startswith("data/"):
                    self.assertIn(os.path.relpath(r["primary_access"], "data"), OUT, r["feed_id"])

    def test_derived_inputs_and_drivers_are_known_outputs(self):
        for o in OUTPUTS:
            ins = [x for x in o["inputs"].split(";") if x]
            for f in ins:
                self.assertIn(f, OUT, (o["file"], f))
            for f in filter(None, o["drivers"].split(";")):
                self.assertIn(f, ins, (o["file"], f))
            if PARAMS[o["rule_id"]]["model"] == "derived" and o["file"].endswith(".csv") and o["file"] not in (
                    "MFV_G8_walkforward_XAU.csv", "MFV_G8_walkforward_XAG.csv"):
                self.assertTrue(ins, o["file"])

    def test_g_is_per_rule_with_basis_and_status(self):
        for k, p in PARAMS.items():
            self.assertTrue(p["g_basis"].strip(), k)
            self.assertIn(p["g_status"], ("PROVISIONAL", "APROBADO"), k)
            timed = p["model"] in ("bd_offset", "prev_month_end") or p["model"].startswith("weekly_before:")
            if (RULES[k].get("pub_local") or "").strip() and timed:
                self.assertTrue(p["g_min"].strip(), k)                  # hora conocida → margen explícito
            if not (RULES[k].get("pub_local") or "").strip() and p["model"] == "bd_offset":
                self.assertEqual(p["g_min"].strip(), "", k)             # hora desconocida → sin margen inventado


# ── A5 · T21 / T22 sobre el historial real (git) y comparación con el motor actual ─────────────────────────────
@unittest.skipUnless(has_git_ref(), "historial de git con %s no disponible" % BASE_REF)
class History(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import replay_freshness as RP
        cls.t21 = RP.replay(ROOT, BASE_REF, T("2026-09-18T00:00Z"), T("2026-09-24T12:00Z"), 30,
                            {"NZD_BOND_10Y.csv", "TONA.csv", "CHF_NOM_10Y.csv"})
        cls.t22 = RP.replay(ROOT, BASE_REF, T("2026-09-09T00:00Z"), T("2026-09-24T23:00Z"), 60)

    @staticmethod
    def state_at(trans, t):
        cur = None
        for x in trans:
            if T(x["at"]) <= t:
                cur = x
        return cur

    def test_t21_nzd_transitions_never_current_during_outage(self):
        tr = self.t21["transitions"]["NZD_BOND_10Y.csv"]
        self.assertEqual(self.state_at(tr, T("2026-09-21T05:30Z"))["state"], "OVERDUE")
        self.assertEqual(self.state_at(tr, T("2026-09-21T05:30Z"))["missing"], ["2026-09-18"])
        self.assertEqual(self.state_at(tr, T("2026-09-22T05:30Z"))["state"], "STALE")
        t = T("2026-09-21T05:30Z")
        while t < T("2026-09-24T04:00Z"):
            self.assertIn(self.state_at(tr, t)["state"], FR.LATE_STATES, t)
            t += timedelta(minutes=30)
        self.assertEqual(self.state_at(tr, T("2026-09-24T05:00Z"))["state"], "CURRENT")
        # el motor actual no lo vio (presupuesto en días hábiles): el nuevo es más estricto, nunca más permisivo
        self.assertEqual([x["state"] for x in self.t21["current_engine_transitions"]["NZD_NOM_RBNZ"]], ["LIVE"])

    def test_t21_tona_no_false_delay_on_japanese_holidays(self):
        tr = self.t21["transitions"]["TONA.csv"]
        t = T("2026-09-18T21:00Z")
        while t < T("2026-09-23T23:50Z"):
            self.assertNotIn(self.state_at(tr, t)["state"], FR.LATE_STATES + ("DUE",), t)
            t += timedelta(minutes=30)

    def test_t22_properties_over_every_instant(self):
        for f, tr in self.t22["transitions"].items():
            for x in tr:
                if x["state"] in ("CURRENT", "NO_PUBLICATION"):
                    self.assertEqual(x["missing"], [], (f, x))           # nunca «al día» con un hueco
                if x["state"] in ("OVERDUE", "STALE"):
                    self.assertTrue(x["missing"], (f, x))
                    self.assertIsNotNone(x["cause"], (f, x))
                    # sin registros de ejecución en el historial: ninguna causa puede presentarse como registrada
                    self.assertIn(x["cause_certainty"], ("incierta", "configuracion"), (f, x))
                    self.assertNotIn(x["cause"], ("CONSULTADA_SIN_NOVEDAD", "EJECUTADA_CON_FALLO", "RECIBIDA_RETENIDA"))

    def test_t22_known_real_delays_and_unknown_schedules(self):
        tr = self.t22["transitions"]["FLOOR_CAD.csv"]
        for t in (T("2026-09-11T12:00Z"), T("2026-09-12T12:00Z"), T("2026-09-13T12:00Z")):
            self.assertIn(self.state_at(tr, t)["state"], FR.LATE_STATES, t)
        for f in ("GB_POLICY.csv", "JP_POLICY.csv", "CH_POLICY.csv", "AU_POLICY.csv", "NZD_OCR.csv"):
            self.assertEqual({x["state"] for x in self.t22["transitions"][f]}, {"UNKNOWN_SCHEDULE"}, f)

    def test_t22_leniency_versus_current_engine_is_only_the_documented_set(self):
        feeds = {a["feed_id"] for a in self.t22["ampliaciones"]}
        self.assertEqual(feeds, {"CHF_ACM"})  # t655u (OWNER 13-dic-2026): NZ_CASH deja de ser model none; ya no es ampliación


# ── informe: solo escribe sus salidas y no toca el motor oficial ────────────────────────────────────────────────
class Report(unittest.TestCase):
    def test_report_writes_only_its_outputs(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        before = {p: os.path.getmtime(p) for p in glob.glob(os.path.join(ROOT, "data", "*.csv"))}
        rc = FRR.main(["--at", "2026-09-24T12:00:00Z", "--out", os.path.join(tmp, "f.json"),
                       "--compare-dir", os.path.join(tmp, "cmp")])
        self.assertEqual(rc, 0)
        with open(os.path.join(tmp, "f.json"), encoding="utf-8") as fh:
            rep = json.load(fh)
        self.assertEqual((rep["mode"], len(rep["outputs"])), ("PARALELO_SIN_AVISOS", len(OUTPUTS)))
        self.assertEqual(len(os.listdir(os.path.join(tmp, "cmp"))), 1)
        self.assertEqual(before, {p: os.path.getmtime(p) for p in glob.glob(os.path.join(ROOT, "data", "*.csv"))})

    def test_official_engine_untouched_and_workflow_step_non_blocking(self):
        with open(os.path.join(ROOT, "scripts", "dashboard_alerts.py"), "rb") as fh:
            self.assertEqual(hashlib.sha256(fh.read()).hexdigest(),
                             "61a22cc27cf6ee1fcc2d6bff161caceb69c253783a0f56b9339981ae5ba1a2e5")  # TELEGRAM · orden expresa de Sander 24-dic-2026 («TAMBIEN DEBES REPARAR ESTO , TODO EL SISTEMA DEBE ESTAR ALINEADO»): dashboard_alerts.py se descongela solo para el texto: metales con régimen no válido y banda candidata del factor; umbrales, avisos y método sin cambio. Hash fefd4019 → 61a22cc2.  # antes: LOTE1 · orden expresa de Sander 24-dic-2026 («te doy permiso para los 4 permisos»): dashboard_alerts.py se descongela solo para (1) quitar el ruido binario antes de los umbrales de §02 y (2) publicar la fecha de tipos más vieja; umbrales y método sin cambio. Hash 9fa220df → fefd4019.  # antes: t417u · orden expresa de Sander 29-nov-2026: dashboard_alerts.py se descongela solo para formatear como NA un floor sin dato (last=None); sin cambio de método. Hash 5b2ff39a → 9fa220df.
        with open(os.path.join(ROOT, ".github", "workflows", "ingest_watch.yml"), encoding="utf-8") as fh:
            wf = fh.read()
        step = wf[wf.index("scripts/freshness_report.py") - 400: wf.index("scripts/freshness_report.py") + 60]
        self.assertIn("continue-on-error: true", step)
        self.assertNotIn("TELEGRAM", step)                               # sin avisos
        for f in (".github/workflows/daily_update.yml", ".github/workflows/cme_options.yml"):
            with open(os.path.join(ROOT, f), encoding="utf-8") as fh:
                self.assertNotIn("freshness_report", fh.read(), f)       # FINAL y opciones sin cambios


# ── t336u · SWPT semanal oficial (jueves 16:30 ET, dato del miércoles) ──────────────────────────────────────────
class SwptWeeklyT336u(unittest.TestCase):
    # t336u, orden expresa Sander 22-nov: SWPT deja NOT_INGESTED y entra en regla weekly:THU / weekly_before:1.

    def test_swpt_has_own_weekly_thursday_rule(self):
        r, p = RULES["SWPT"], PARAMS["SWPT"]
        self.assertEqual(r["frequency"], "weekly:THU")
        self.assertEqual(r["pub_local"], "16:30")
        self.assertEqual(r["timezone"], "America/New_York")
        self.assertEqual(r["calendar"], "US")
        self.assertEqual(p["model"], "weekly_before:1")
        self.assertNotIn("SWPT", (RULES["NOT_INGESTED"].get("feeds") or "").split(";"))
        self.assertEqual(OUT["SWPT.csv"]["rule_id"], "SWPT")

    def test_thursday_publication_expects_wednesday_observation(self):
        # 19-nov-2026 jueves hábil US: publicación 16:30 ET = 21:30Z; obs = mié 18-nov.
        pubs = FR.publications(RULES["SWPT"], PARAMS["SWPT"], "US", "America/New_York", CALS, T("2026-11-19T22:45Z"))
        d, due, _ = pubs[0]
        self.assertEqual(d, date(2026, 11, 18))
        self.assertEqual(due, datetime(2026, 11, 19, 21, 30, tzinfo=UTC))

    def test_thanksgiving_moves_publication_to_next_us_business_day(self):
        # jue 26-nov-2026 Thanksgiving: no hay publicación ese día; pasa al vie 27 16:30 ET.
        # Obs = último hábil ≤ 25-nov (mié 25).
        pubs = FR.publications(RULES["SWPT"], PARAMS["SWPT"], "US", "America/New_York", CALS, T("2026-11-27T23:00Z"))
        d, due, _ = pubs[0]
        self.assertEqual(due.astimezone(ZoneInfo("America/New_York")).strftime("%Y-%m-%d %H:%M"), "2026-11-27 16:30")
        self.assertEqual(d, date(2026, 11, 25))
        dues = [x[1].astimezone(ZoneInfo("America/New_York")).date() for x in pubs]
        self.assertNotIn(date(2026, 11, 26), dues)

    def test_current_when_wednesday_obs_present_after_thursday_pub(self):
        # AL DÍA CON LA FUENTE: con la obs del miércoles tras la hora oficial del jueves, estado CURRENT.
        r = ev("SWPT.csv", T("2026-11-19T22:45Z"), ["2026-11-18"])
        self.assertEqual(r["state"], "CURRENT")
        r = ev("SWPT.csv", T("2026-11-19T22:45Z"), ["2026-11-11"])
        self.assertIn(r["state"], FR.LATE_STATES)




if __name__ == "__main__":
    unittest.main()
