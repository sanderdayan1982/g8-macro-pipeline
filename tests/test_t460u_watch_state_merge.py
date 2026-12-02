"""t460u · driver de merge JSON por clave para data/_ingest/watch_state.json (orden de Sander, 2-dic-2026).

Unitarios del driver, CLI (JSON roto → falla y no toca %A) e integración con repos git temporales y un
``rebase -X theirs`` real: por git_push_retry.sh y por vps_git_push.commit_and_push. Comprueba que el driver
de .gitattributes se usa de verdad (gana a -X theirs) y que sin él se pierde la escritura del otro job.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts", "tools"))
sys.path.insert(0, os.path.join(ROOT, "vps"))
import watch_state_merge as M  # noqa: E402
import vps_git_push as P  # noqa: E402

DRIVER = os.path.join(ROOT, "scripts", "tools", "watch_state_merge.py")
RETRY = os.path.join(ROOT, "scripts", "tools", "git_push_retry.sh")
WS = "data/_ingest/watch_state.json"


def alert(text, ts):
    return {"text": text, "sent_ts": ts}


def doc(active=None, pending=None, notified=None, **extra):
    d = {"active": active or {}, "pending": pending or []}
    if notified is not None:
        d["notified_day"] = notified
    d.update(extra)
    return d


def merge(base, ours, theirs):
    enc = lambda d: json.dumps(d).encode("utf-8")  # noqa: E731
    return json.loads(M.merge_bytes(enc(base), enc(ours), enc(theirs)).decode("utf-8"))


class MergeRules(unittest.TestCase):
    def test_two_writers_with_different_alerts_keep_both(self):
        base = doc({"a": alert("A", 1)})
        ours = doc({"a": alert("A", 1), "x": alert("X", 100)})          # main: otro job añadió X
        theirs = doc({"a": alert("A", 1), "y": alert("Y", 200)})        # este job añadió Y
        out = merge(base, ours, theirs)
        self.assertEqual(set(out["active"]), {"a", "x", "y"})

    def test_same_alert_newest_sent_ts_wins_either_side(self):
        base = doc({"k": alert("viejo", 1)})
        new_ours = merge(base, doc({"k": alert("de main", 500)}), doc({"k": alert("de este job", 300)}))
        self.assertEqual(new_ours["active"]["k"], alert("de main", 500))
        new_theirs = merge(base, doc({"k": alert("de main", 300)}), doc({"k": alert("de este job", 500)}))
        self.assertEqual(new_theirs["active"]["k"], alert("de este job", 500))

    def test_resolved_alert_is_not_resurrected_but_a_changed_one_is_kept(self):
        base = doc({"r": alert("R", 1), "c": alert("C", 1)})
        ours = doc({"c": alert("C2", 9)})                                # main: resolvió r y cambió c
        theirs = doc({"r": alert("R", 1)})                               # este job: no tocó r, borró c
        out = merge(base, ours, theirs)
        self.assertNotIn("r", out["active"])
        self.assertEqual(out["active"]["c"], alert("C2", 9))

    def test_notified_day_union_and_newest_day_wins(self):
        base = doc(notified={})
        ours = doc(notified={"a": {"day": "2026-12-02", "ts": 10}, "k": {"day": "2026-12-02", "ts": 5}})
        theirs = doc(notified={"b": {"day": "2026-12-02", "ts": 7}, "k": {"day": "2026-12-03", "ts": 1}})
        out = merge(base, ours, theirs)["notified_day"]
        self.assertEqual(set(out), {"a", "b", "k"})
        self.assertEqual(out["k"], {"day": "2026-12-03", "ts": 1})     # el día manda sobre el ts
        ours["notified_day"]["k"] = {"day": "2026-12-03", "ts": 9}
        out = merge(base, ours, theirs)["notified_day"]
        self.assertEqual(out["k"], {"day": "2026-12-03", "ts": 9})     # mismo día: gana el ts

    def test_doctor_newest_mark_wins_and_extra_keys_are_united(self):
        base = doc(doctor={"day": "2026-12-01", "digest": "d0"})
        ours = doc(doctor={"day": "2026-12-02", "digest": "d2", "ts": 50}, otra={"day": "2026-12-02", "ts": 1})
        theirs = doc(doctor={"day": "2026-12-02", "digest": "d1", "ts": 40}, nueva={"x": 1})
        out = merge(base, ours, theirs)
        self.assertEqual(out["doctor"]["digest"], "d2")
        self.assertIn("otra", out)
        self.assertEqual(out["nueva"], {"x": 1})
        # solo uno cambió la marca (el otro la conserva de la base): se queda la cambiada
        out = merge(base, doc(doctor=base["doctor"]), doc(doctor={"day": "2026-12-02", "digest": "d9"}))
        self.assertEqual(out["doctor"]["digest"], "d9")

    def test_pending_union_without_duplicates_cap_50(self):
        ours = doc(pending=["a", "b"] + ["o%d" % i for i in range(30)])
        theirs = doc(pending=["b", "c"] + ["t%d" % i for i in range(30)])
        out = merge(doc(), ours, theirs)["pending"]
        self.assertEqual(len(out), 50)
        self.assertEqual(len(out), len(set(out)))
        self.assertEqual(out[-1], "t29")                                # se queda con las últimas, como undelivered[-50:]
        small = merge(doc(), doc(pending=["a", "b"]), doc(pending=["b", "c"]))["pending"]
        self.assertEqual(small, ["a", "b", "c"])

    def test_pending_delivered_by_one_side_does_not_come_back(self):
        base = doc(pending=["p"])
        self.assertEqual(merge(base, doc(pending=[]), doc(pending=["p", "q"]))["pending"], ["q"])

    def test_notified_day_absent_everywhere_stays_absent(self):
        self.assertNotIn("notified_day", merge(doc(), doc(), doc()))

    def test_output_format_matches_alertbook(self):
        raw = M.merge_bytes(b"{}", b'{"active": {"b": {"text": "\xc3\xa1", "sent_ts": 1}}}', b"{}")
        self.assertEqual(raw.decode("utf-8"), json.dumps(
            {"active": {"b": {"text": "á", "sent_ts": 1}}, "pending": []}, indent=1, ensure_ascii=False, sort_keys=True))


class BrokenJsonFails(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.t, ignore_errors=True)

    def run_cli(self, base, ours, theirs):
        paths = []
        for name, content in (("base", base), ("ours", ours), ("theirs", theirs)):
            p = os.path.join(self.t, name)
            with open(p, "wb") as fh:
                fh.write(content)
            paths.append(p)
        r = subprocess.run([sys.executable, DRIVER] + paths, capture_output=True, text=True)
        with open(paths[1], "rb") as fh:
            return r.returncode, fh.read(), r.stderr

    def test_broken_json_on_any_side_fails_and_keeps_current_untouched(self):
        good = b'{"active": {}, "pending": []}'
        for label, args in (("base", (b"{rota", good, good)), ("ours", (good, b"{rota", good)),
                            ("theirs", (good, good, b"")), ("raíz", (good, good, b"[1]")),
                            ("forma", (good, good, b'{"active": []}'))):
            rc, cur, err = self.run_cli(*args)
            self.assertNotEqual(rc, 0, label)
            self.assertIn("conflicto real", err, label)
            if label != "ours":
                self.assertEqual(cur, good, label)

    def test_empty_base_is_a_valid_add_add(self):
        rc, cur, _ = self.run_cli(b"", b'{"active": {"a": {"text": "A", "sent_ts": 1}}}',
                                  b'{"active": {"b": {"text": "B", "sent_ts": 2}}}')
        self.assertEqual(rc, 0)
        self.assertEqual(set(json.loads(cur)["active"]), {"a", "b"})


@unittest.skipUnless(shutil.which("git") and shutil.which("bash") and shutil.which("python3"), "sin git/bash/python3")
class GitIntegration(unittest.TestCase):
    """Repos temporales: remoto bare + dos clones (dos jobs), rebase -X theirs real."""

    def setUp(self):
        self.t = tempfile.mkdtemp()
        self.remote = os.path.join(self.t, "remote.git")
        self.git(self.t, "init", "-q", "--bare", "-b", "main", self.remote)
        seed = os.path.join(self.t, "seed")
        self.git(self.t, "clone", "-q", self.remote, seed)
        self.cfg(seed)
        os.makedirs(os.path.join(seed, "scripts", "tools"))
        for rel in (".gitattributes", "scripts/tools/watch_state_merge.py", "scripts/tools/git_push_retry.sh"):
            shutil.copy(os.path.join(ROOT, rel), os.path.join(seed, rel))
        self.write(seed, WS, self.dump(doc({"base": alert("B", 1)})))
        self.write(seed, "data/otro.txt", "o0\n")
        self.git(seed, "add", ".")
        self.git(seed, "commit", "-qm", "seed")
        self.git(seed, "push", "-q", "origin", "HEAD:main")

    def tearDown(self):
        shutil.rmtree(self.t, ignore_errors=True)

    @staticmethod
    def dump(d):
        return json.dumps(d, indent=1, ensure_ascii=False, sort_keys=True)

    def git(self, cwd, *args):
        return subprocess.run(["git"] + list(args), cwd=cwd, capture_output=True, text=True, check=True).stdout

    def cfg(self, path):
        self.git(path, "config", "user.email", "t@t")
        self.git(path, "config", "user.name", "t")

    def write(self, path, rel, text):
        dest = os.path.join(path, rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)

    def clone(self, name):
        path = os.path.join(self.t, name)
        self.git(self.t, "clone", "-q", self.remote, path)
        self.cfg(path)
        return path

    def remote_state(self):
        return json.loads(self.git(self.t, "--git-dir", self.remote, "show", "main:" + WS))

    def remote_head(self):
        return self.git(self.t, "--git-dir", self.remote, "rev-parse", "main").strip()

    def commit_state(self, path, d):
        self.write(path, WS, self.dump(d))
        self.git(path, "add", WS)
        self.git(path, "commit", "-qm", "watch_state")

    def push_script(self, path):
        r = subprocess.run(["bash", os.path.join(path, "scripts", "tools", "git_push_retry.sh"), "2"],
                           cwd=path, capture_output=True, text=True, timeout=180)
        return r.returncode, r.stdout + r.stderr

    # --- control: sin el driver, -X theirs pierde la escritura del otro job (el problema que corrige t460u)
    def test_control_without_driver_x_theirs_loses_the_other_write(self):
        a, b = self.clone("a"), self.clone("b")
        self.commit_state(a, doc({"base": alert("B", 1), "x": alert("X", 100)}))
        self.git(a, "push", "-q", "origin", "HEAD:main")
        self.commit_state(b, doc({"base": alert("B", 1), "y": alert("Y", 200)}))
        os.remove(os.path.join(b, ".gitattributes"))
        self.git(b, "commit", "-qam", "sin atributos")
        self.git(b, "fetch", "-q", "origin", "main")
        self.git(b, "rebase", "-q", "-X", "theirs", "origin/main")
        with open(os.path.join(b, WS), encoding="utf-8") as fh:
            self.assertNotIn("x", json.load(fh)["active"])

    def test_push_retry_script_keeps_both_writers_alerts(self):
        a, b = self.clone("a"), self.clone("b")
        self.commit_state(a, doc({"base": alert("B", 1), "x": alert("X", 100)}, notified={"x": {"day": "d", "ts": 1}},
                                 doctor={"day": "2026-12-02", "digest": "da"}))
        rc, out = self.push_script(a)
        self.assertEqual(rc, 0, out)
        self.commit_state(b, doc({"base": alert("B", 1), "y": alert("Y", 200)}, notified={"y": {"day": "d", "ts": 2}}))
        rc, out = self.push_script(b)                                   # rebase -X theirs real sobre el push de A
        self.assertEqual(rc, 0, out)
        st = self.remote_state()
        self.assertEqual(set(st["active"]), {"base", "x", "y"})
        self.assertEqual(set(st["notified_day"]), {"x", "y"})
        self.assertEqual(st["doctor"]["digest"], "da")
        self.assertEqual(self.git(b, "config", "--get", "merge.watchStateJson.name").strip(), "watch_state.json merge by key")

    def test_push_retry_script_same_alert_newest_wins(self):
        a, b = self.clone("a"), self.clone("b")
        self.commit_state(a, doc({"base": alert("de A (nueva)", 900)}))
        self.assertEqual(self.push_script(a)[0], 0)
        self.commit_state(b, doc({"base": alert("de B (vieja)", 300)}))
        self.assertEqual(self.push_script(b)[0], 0)
        self.assertEqual(self.remote_state()["active"]["base"], alert("de A (nueva)", 900))

    def test_push_retry_script_broken_json_fails_and_does_not_push(self):
        a, b = self.clone("a"), self.clone("b")
        self.commit_state(a, doc({"x": alert("X", 1)}))
        self.write(a, WS, "{rota")
        self.git(a, "commit", "-qam", "roto")
        self.git(a, "push", "-q", "origin", "HEAD:main")                # main trae un JSON roto
        head = self.remote_head()
        self.commit_state(b, doc({"y": alert("Y", 2)}))
        rc, out = self.push_script(b)
        self.assertNotEqual(rc, 0, out)
        self.assertEqual(self.remote_head(), head)                      # no se empujó nada: no gana ningún lado

    def test_vps_commit_and_push_keeps_both_writers_alerts(self):
        a, b = self.clone("a"), self.clone("b")
        self.write(a, WS, self.dump(doc({"base": alert("B", 1), "x": alert("X", 100)})))
        self.write(b, WS, self.dump(doc({"base": alert("B", 1), "y": alert("Y", 200)})))
        msg = "[vps-push] watch_state [skip netlify]"
        self.assertTrue(P.commit_and_push(a, (WS,), msg, token="x")["changed"])
        out = P.commit_and_push(b, (WS,), msg, token="x")              # rebase -X theirs real
        self.assertTrue(out["changed"])
        self.assertEqual(set(self.remote_state()["active"]), {"base", "x", "y"})
        cfg = self.git(b, "config", "--get", "merge.watchStateJson.driver")
        self.assertIn("watch_state_merge.py", cfg)
        self.assertIn("%O %A %B", cfg)

    def test_vps_commit_and_push_broken_json_aborts(self):
        a, b = self.clone("a"), self.clone("b")
        self.write(a, WS, "{rota")
        self.assertTrue(P.commit_and_push(a, (WS,), "[vps-push] roto [skip netlify]", token="x")["changed"])
        head = self.remote_head()
        self.write(b, WS, self.dump(doc({"y": alert("Y", 2)})))
        with self.assertRaises(P.PushError):
            P.commit_and_push(b, (WS,), "[vps-push] watch_state [skip netlify]", token="x")
        self.assertEqual(self.remote_head(), head)

    def test_vps_without_helper_in_clone_falls_back_to_text_merge(self):
        a = self.clone("a")
        os.remove(os.path.join(a, "scripts", "tools", "watch_state_merge.py"))
        self.assertFalse(P.register_watch_state_driver(a, dict(os.environ)))

    def test_gitattributes_registers_only_watch_state(self):
        with open(os.path.join(ROOT, ".gitattributes"), encoding="utf-8") as fh:
            lines = [l.strip() for l in fh if "watchStateJson" in l and not l.lstrip().startswith("#")]
        self.assertEqual(lines, [WS + " merge=watchStateJson"])


if __name__ == "__main__":
    unittest.main()
