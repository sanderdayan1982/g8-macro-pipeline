"""t469u: el verify de usd-factor compara privado contra privado y un rc≠0 hace fallar la unidad.

Orden de Sander t469u (3-dic-2026): 1) la corrección de metals (t417u): verify con --workspace, privado contra
privado; después, opción A: un verify con rc≠0 se anota como error → main() devuelve rc 1 (la unidad falla y salta
g8-alarm@); el Telegram de ingest_watch nombra los ficheros que no coinciden, sin cifras y sin «salidas
restauradas»; y la salida del verify se escribe en el journal (solo cuentas y rutas).
Test nuevo. No modifica ningún test existente. Datos sintéticos: sin cifras de CME/ICE.
"""
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from unittest import mock

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
for sub in ("vps", os.path.join("scripts", "tools"), "scripts"):
    sys.path.insert(0, os.path.join(ROOT, sub))
import usd_factor_vps as U  # noqa: E402
import private_data as PD  # noqa: E402
import ingest_watch  # noqa: E402
import vps_job_common as C  # noqa: E402

try:
    import yaml
except ImportError:
    yaml = None

PRIVATE_DIR = "data/alerts/private"
# Contenido sintético: las claves prohibidas existen (walls…), los valores son marcadores, no cifras.
FULL_BRIEF = {"asof": "d1", "walls": ["marcador"], "pin": "marcador", "msg": "m"}
FULL_STATE = {"asof": "d1", "walls": ["marcador"], "msg": "s"}
TOKENS = {"G8_FULL": "tok-full", "G8_DATA_READ_CI": "tok-read", "G8_DATA_WRITE": "tok-write",
          "TELEGRAM_BOT_TOKEN": "tok-tg", "TELEGRAM_CHAT_ID": "chat"}


def wjson(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2, sort_keys=True)
        fh.write("\n")


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "init.defaultBranch=main"]
                          + list(args), cwd=cwd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          universal_newlines=True).stdout


def run_verify(clone, workspace=None):
    cmd = [sys.executable, os.path.join(ROOT, "scripts", "tools", "private_data.py"), "verify", clone,
           "--rows", "11,12"]
    cmd += ["--workspace", workspace] if workspace else ["--workspace", "."]
    return subprocess.run(cmd, cwd=workspace or tempfile.gettempdir(), stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, universal_newlines=True)


class Scratch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)


class VerifyWorkspace(Scratch):
    def _layout(self):
        """workdir con el público ya proyectado y data/alerts/private/ con las copias completas; clon con lo empujado."""
        wd, clone = os.path.join(self.tmp, "wd"), os.path.join(self.tmp, "g8data")
        os.makedirs(os.path.join(clone, ".git"))
        for name, full, keys in (("brief.json", FULL_BRIEF, PD.BRIEF_KEYS), ("state.json", FULL_STATE, PD.SHARED_KEYS)):
            wjson(os.path.join(wd, PRIVATE_DIR, name), full)
            wjson(os.path.join(wd, "data/alerts", name), PD.public_projection(full, keys))
            wjson(os.path.join(clone, "data/alerts", name), full)  # lo que el job empujó al repo privado
        return wd, clone

    def test_workspace_prefers_private_copy_and_falls_back_to_public(self):
        wd, _ = self._layout()
        os.remove(os.path.join(wd, PRIVATE_DIR, "state.json"))
        ws = os.path.join(self.tmp, "ws")
        got = U.verify_workspace(wd, ws)
        self.assertEqual(got, {"data/alerts/brief.json": "private", "data/alerts/state.json": "public"})
        with open(os.path.join(ws, "data/alerts/brief.json"), encoding="utf-8") as fh:
            self.assertIn("walls", json.load(fh))  # la copia privada, no la proyección pública
        with open(os.path.join(ws, "data/alerts/state.json"), encoding="utf-8") as fh:
            self.assertNotIn("walls", json.load(fh))

    def test_workspace_skips_missing_files(self):
        wd = os.path.join(self.tmp, "vacio")
        os.makedirs(wd)
        self.assertEqual(U.verify_workspace(wd, os.path.join(self.tmp, "ws")), {})

    def test_private_vs_private_is_rc0_and_the_old_comparison_was_rc1(self):
        wd, clone = self._layout()
        # comparación anterior (workspace = workdir con el público proyectado): el falso positivo de t468u p.4
        old = run_verify(clone, wd)
        self.assertEqual(old.returncode, 1)
        self.assertIn("differ=2", old.stdout)
        ws = os.path.join(self.tmp, "ws")
        U.verify_workspace(wd, ws)
        new = run_verify(clone, ws)
        self.assertEqual(new.returncode, 0, new.stdout + new.stderr)
        self.assertIn("compared=2 same=2 differ=0", new.stdout)

    def test_projected_public_equals_public_path_when_no_private_copy(self):
        # sin copias privadas el verify usa el público; si el clon tiene lo mismo, rc 0
        wd, clone = self._layout()
        shutil.rmtree(os.path.join(wd, PRIVATE_DIR))
        for name, full, keys in (("brief.json", FULL_BRIEF, PD.BRIEF_KEYS), ("state.json", FULL_STATE, PD.SHARED_KEYS)):
            wjson(os.path.join(clone, "data/alerts", name), PD.public_projection(full, keys))
        ws = os.path.join(self.tmp, "ws")
        self.assertEqual(set(U.verify_workspace(wd, ws).values()), {"public"})
        self.assertEqual(run_verify(clone, ws).returncode, 0)


class VerifyStep(Scratch):
    def _call(self, clone, ws):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc, differ = U.verify_step([sys.executable, os.path.join(ROOT, "scripts/tools/private_data.py"), "verify",
                                        clone, "--rows", "11,12", "--workspace", ws], ws, dict(os.environ))
        return rc, differ, buf.getvalue()

    def test_different_files_give_rc1_and_names_in_journal(self):
        clone, ws = os.path.join(self.tmp, "g8data"), os.path.join(self.tmp, "ws")
        os.makedirs(os.path.join(clone, ".git"))
        wjson(os.path.join(clone, "data/alerts/brief.json"), FULL_BRIEF)
        wjson(os.path.join(ws, "data/alerts/brief.json"), FULL_BRIEF)
        wjson(os.path.join(clone, "data/alerts/state.json"), FULL_STATE)
        wjson(os.path.join(ws, "data/alerts/state.json"), {"asof": "otro"})
        rc, differ, out = self._call(clone, ws)
        self.assertEqual(rc, 1)
        self.assertEqual(differ, ["data/alerts/state.json"])
        self.assertIn("[usd_factor_vps] verify: compared=2 same=1 differ=1", out)
        self.assertIn("[usd_factor_vps] verify: data/alerts/state.json", out)
        self.assertNotIn("salida suprimida", out)

    def test_journal_never_prints_content_only_counts_and_paths(self):
        fake = mock.Mock(returncode=1, stdout="compared=2 same=0 differ=2\ndiffer:\ndata/alerts/brief.json\n"
                                              "walls: 1.23456 strike 99.5\n{\"oi\": 4242}\n",
                         stderr="private_data: no está el clon\nTraceback (most recent call last): valor 3.14159\n")
        buf = io.StringIO()
        with mock.patch.object(U.subprocess, "run", return_value=fake), contextlib.redirect_stdout(buf):
            rc, differ = U.verify_step(["x"], ".", {})
        out = buf.getvalue()
        self.assertEqual((rc, differ), (1, ["data/alerts/brief.json"]))
        for figure in ("1.23456", "99.5", "4242", "3.14159", "walls", "Traceback"):
            self.assertNotIn(figure, out)
        self.assertIn("3 líneas omitidas", out)
        self.assertIn("private_data: no está el clon", out)

    def test_error_and_detail_text_carry_only_paths(self):
        d = ["data/alerts/brief.json", "data/alerts/state.json"]
        self.assertEqual(U.verify_error(1, d), "private verify rc=1: no coinciden data/alerts/brief.json,data/alerts/state.json")
        self.assertEqual(U.verify_error(2, []), "private verify rc=2 (ver el journal)")
        self.assertEqual(U.verify_detail(0, []), "private_data verify rc=0")
        self.assertEqual(U.verify_detail(1, d), "private_data verify rc=1 differ=data/alerts/brief.json,data/alerts/state.json")
        long_detail = U.verify_detail(1, ["data/alerts/%s.json" % ("a" * 100)] * 8)
        self.assertLessEqual(len(long_detail), 300)
        self.assertTrue(long_detail.endswith(".json"))  # rutas enteras, nunca cortadas a medias


class UnitFails(Scratch):
    """run() y main() de verdad, con git real y private_data.py real; solo la red y los pasos de cálculo van simulados."""

    def _env(self):
        env = dict(TOKENS, G8_USDF_LOCK=os.path.join(self.tmp, "usdf.lock"),
                   G8_SHARED_ALERTS_LOCK=os.path.join(self.tmp, "shared.lock"))
        p = mock.patch.dict(os.environ, env, clear=False)
        p.start()
        self.addCleanup(p.stop)

    def _workdir(self):
        wd = os.path.join(self.tmp, "work")
        os.makedirs(os.path.join(wd, "scripts", "tools"))
        git(self.tmp, "init", "-q", wd)
        for name in ("brief.json", "state.json"):
            wjson(os.path.join(wd, "data/alerts", name), {})
        git(wd, "add", "-A")
        git(wd, "commit", "-q", "-m", "seed")
        shutil.copy(os.path.join(ROOT, "scripts/tools/private_data.py"), os.path.join(wd, "scripts/tools/private_data.py"))
        return wd

    def _main(self, wd, diverge_clone):
        self._env()
        calls = []

        def fake_step(cmd, workdir, env, secrets=(), timeout=1200, log=None):
            calls.append(list(cmd))
            script = os.path.basename(cmd[1]) if len(cmd) > 1 else ""
            if script == "private_data.py" and cmd[2] == "pull":
                os.makedirs(os.path.join(cmd[3], ".git"))
                for name in ("brief.json", "state.json"):
                    wjson(os.path.join(cmd[3], "data/alerts", name), {})
            elif script == "dashboard_alerts.py":
                wjson(os.path.join(workdir, "data/alerts/brief.json"), FULL_BRIEF)
                wjson(os.path.join(workdir, "data/alerts/state.json"), FULL_STATE)
            elif script == "ingest_watch.py":
                with open(cmd[cmd.index("--result") + 1], "w", encoding="utf-8") as fh:
                    json.dump({"delivery": "NOTHING"}, fh)
            return 0

        def fake_commit(cwd, allowed, message, token, remote="origin", branch="main", owned=None):
            if diverge_clone and "/g8data" in cwd.replace(os.sep, "/"):
                # el clon privado acaba con otra cosa que lo empujado: el verify tiene que verlo
                wjson(os.path.join(cwd, "data/alerts/state.json"), {"asof": "divergente"})
            return {"sha": "abc12345", "changed": True, "files": list(allowed)}

        import vps_git_push as P
        state = os.path.join(self.tmp, "state.json")
        with mock.patch.object(U, "step", fake_step), \
                mock.patch.object(P, "prepare_git_home", lambda cwd: (self.tmp, os.path.join(self.tmp, "gitconfig"))), \
                mock.patch.object(P, "commit_and_push", fake_commit), \
                mock.patch.object(P, "fetch_ff_only", lambda *a, **k: None), \
                mock.patch.object(C, "start_clean", lambda *a, **k: []), \
                mock.patch.object(C, "unstage_all", lambda *a, **k: None), \
                mock.patch.object(C, "restore_paths", lambda *a, **k: None), \
                mock.patch.object(C, "publish_record", lambda *a, **k: None), \
                contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
            rc = U.main(["--workdir", wd, "--state", state])
        with open(state, encoding="utf-8") as fh:
            rec = json.load(fh)
        return rc, rec, calls, out.getvalue()

    def test_matching_private_copies_unit_succeeds_with_verify_rc0(self):
        rc, rec, calls, out = self._main(self._workdir(), diverge_clone=False)
        self.assertEqual(rc, 0, rec)
        self.assertTrue(rec["ok"])
        self.assertEqual(rec["verify_rc"], 0)
        self.assertIn("verify: compared=2 same=2 differ=0", out)
        rec_call = [c for c in calls if "record" in c and "private_verify_usd_factor" in c][0]
        self.assertEqual(rec_call[rec_call.index("--detail") + 1], "private_data verify rc=0")

    def test_different_verify_fails_the_unit_and_names_the_files(self):
        rc, rec, calls, out = self._main(self._workdir(), diverge_clone=True)
        self.assertEqual(rc, 1)
        self.assertFalse(rec["ok"])
        self.assertEqual(rec["verify_rc"], 1)
        self.assertEqual(rec["consecutive_fail"], 1)
        self.assertIn("private verify rc=1: no coinciden data/alerts/state.json", rec["error"])
        self.assertIn("verify: data/alerts/state.json", out)
        rec_call = [c for c in calls if "record" in c and "private_verify_usd_factor" in c][0]
        self.assertEqual(rec_call[rec_call.index("private_verify_usd_factor") + 1], "1")
        self.assertEqual(rec_call[rec_call.index("--detail") + 1],
                         "private_data verify rc=1 differ=data/alerts/state.json")

    def test_publication_is_not_blocked_by_the_verify_error(self):
        # el error se anota después del push público y privado: la publicación ya salió
        rc, rec, calls, out = self._main(self._workdir(), diverge_clone=True)
        self.assertEqual(rec["sha"], "abc12345")

    def test_order_in_run_source(self):
        src = open(os.path.join(ROOT, "vps/usd_factor_vps.py"), encoding="utf-8").read()
        run = src[src.index("def run(workdir):"):]
        ws = run.index("verify_workspace(workdir, vws)")
        vs = run.index("verify_step([py")
        err = run.index('out["errors"].append(verify_error(vrc, vdiff))')
        rec = run.index('"record", "private_verify_usd_factor"')
        self.assertLess(ws, vs)
        self.assertLess(vs, err)
        self.assertLess(err, rec)
        self.assertIn('"--workspace", vws', run)
        self.assertNotIn("salida suprimida", src[src.index("def verify_step"):src.index("def verify_names")])


class TelegramText(Scratch):
    def _alerts(self, detail):
        root = os.path.join(self.tmp, "view")
        latest = os.path.join(root, "data/_ingest/latest")
        os.makedirs(latest)
        os.makedirs(os.path.join(root, "sources"))
        shutil.copy(os.path.join(ROOT, "sources/actions_jobs.csv"), os.path.join(root, "sources"))
        written = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        step = {"name": "private_verify_usd_factor", "rc": 1, "status": "FAILED", "phase": "record",
                "finished_utc": written}
        if detail:
            step["detail"] = detail
        wjson(os.path.join(latest, "actions__job_verify_usd_factor.json"),
              {"job": "verify_usd_factor", "executor": "actions", "run_id": None, "written_utc": written,
               "failed": [{"name": "private_verify_usd_factor", "rc": 1, "status": "FAILED"}], "steps": [step],
               "restored": [], "unrestorable": [], "time_limited": []})
        alerts = {}
        ingest_watch.check_actions(root, datetime.now(timezone.utc), alerts, {})
        return alerts["actions:job:verify_usd_factor:step:private_verify_usd_factor"]

    def test_names_files_without_figures_and_without_restored_outputs(self):
        txt = self._alerts("private_data verify rc=1 differ=data/alerts/brief.json,data/alerts/state.json")
        self.assertIn("data/alerts/brief.json", txt)
        self.assertIn("data/alerts/state.json", txt)
        self.assertNotIn("salidas válidas", txt)
        self.assertNotIn("restauraron", txt)
        self.assertEqual(re.findall(r"\d+", txt), ["1"])  # solo el código de salida: ninguna cifra más

    def test_without_file_list_still_not_misleading(self):
        txt = self._alerts("private_data verify rc=1")
        self.assertNotIn("salidas válidas", txt)
        self.assertNotIn("restauraron", txt)
        self.assertEqual(re.findall(r"\d+", txt), ["1"])

    def test_non_path_detail_is_not_echoed(self):
        txt = self._alerts("private_data verify rc=1 differ=walls:1.23456,{oi}")
        self.assertNotIn("1.23456", txt)
        self.assertNotIn("walls", txt)

    def test_other_failed_steps_keep_their_text(self):
        # el texto de los demás pasos no cambia: sigue el literal anterior en ingest_watch
        src = open(os.path.join(ROOT, "scripts/ingest_watch.py"), encoding="utf-8").read()
        self.assertIn("Sus salidas válidas se \"\n                \"conservan; las inválidas se restauraron al último válido.", src)
        self.assertEqual(ingest_watch._verify_differ_paths("sin lista"), [])


@unittest.skipIf(yaml is None, "pyyaml no disponible")
class WorkflowAligned(unittest.TestCase):
    def test_usd_factor_yml_verifies_private_against_private(self):
        with open(os.path.join(ROOT, ".github/workflows/usd_factor.yml"), encoding="utf-8") as fh:
            doc = yaml.safe_load(fh)
        steps = [s for j in doc["jobs"].values() for s in j["steps"] if s.get("name") == "Private data verify"]
        self.assertEqual(len(steps), 1)
        run = steps[0]["run"]
        self.assertTrue(steps[0]["continue-on-error"])  # el workflow no cambia de semántica: solo la comparación
        self.assertIn('"data/alerts/private/$n"', run)
        self.assertIn('--rows 11,12 --workspace "$vws"', run)
        self.assertLess(run.index('cp "data/alerts/private/$n"'), run.index("private_data.py verify"))
        self.assertIn("workflow_dispatch:", open(os.path.join(ROOT, ".github/workflows/usd_factor.yml"),
                                                  encoding="utf-8").read())


if __name__ == "__main__":
    unittest.main()
