"""t415u: tres fallos de metals-shadow/weekly (27/28-nov). Fixtures sintéticos, sin cifras CME/ICE.

1. build_brief no revienta con un floor NA/PROXY (last=None).
2. El scrub de la cadena conserva el .gitkeep versionado y el push público no aborta.
3. El verify privado compara las copias de data/alerts/private, no el path público proyectado.
No modifica ningún test existente.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "tools"))
sys.path.insert(0, str(ROOT / "vps"))
import dashboard_alerts as D  # noqa: E402
import private_data as PD  # noqa: E402
import metals_vps as M  # noqa: E402
import vps_git_push as P  # noqa: E402


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True,
                          env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@x",
                                   GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@x")).stdout


class FloorWithoutLast(unittest.TestCase):
    def test_floor_bp_formats_none_as_na(self):
        self.assertEqual(D._floor_bp({"last": None, "badge": "NA"}), "NA")
        self.assertEqual(D._floor_bp({"last": 1.234, "badge": "AMPLE"}), "+1.2 bp")

    def test_build_brief_survives_proxy_floor(self):
        st = {"floors": {"NZD": {"badge": "NA", "zband": "", "last": None, "date": "2099-01-01", "proxy": True},
                         "EUR": {"badge": "AMPLE", "zband": "", "last": 1.0, "date": "2099-01-01"}}}
        with tempfile.TemporaryDirectory() as tmp:
            old = D.BRIEF_PATH
            D.BRIEF_PATH = os.path.join(tmp, "alerts", "brief.json")
            try:
                D.build_brief(st, [])
                doc = json.load(open(D.BRIEF_PATH, encoding="utf-8"))
            finally:
                D.BRIEF_PATH = old
        text = next(b["text"] for b in doc["bullets"] if b["sec"] == "§02 Floor spreads")
        self.assertIn("NZD NA NA", text)

    def test_baseline_summary_survives_proxy_floor(self):
        st = {"floors": {"NZD": {"badge": "NA", "zband": "", "last": None, "date": "2099-01-01", "proxy": True}}}
        out = D.summary_baseline(st)
        self.assertIn("NZD  NA  NA", out if isinstance(out, str) else "\n".join(out))


class CanonicalGitkeepSurvivesScrub(unittest.TestCase):
    def _repo(self, tmp):
        work = os.path.join(tmp, "work")
        os.makedirs(work)
        subprocess.run(["git", "init", "-q", "-b", "main", work], check=True, capture_output=True)
        _write(os.path.join(work, "data/options/canonical/.gitkeep"), "")
        _write(os.path.join(work, "data/_ingest/health.json"), '{"ok":1}\n')
        _git(work, "add", "-A")
        _git(work, "commit", "-qm", "head")
        return work

    def test_scrub_keeps_tracked_gitkeep_and_removes_chain(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = self._repo(tmp)
            _write(os.path.join(work, "data/options/canonical/2099-01-01/QQ.csv"), "synthetic-fixture\n")
            _write(os.path.join(work, "data/options/canonical/loose.csv"), "synthetic-fixture\n")
            M.scrub_licensed(work)
            self.assertTrue(os.path.isfile(os.path.join(work, "data/options/canonical/.gitkeep")))
            self.assertEqual(os.listdir(os.path.join(work, "data/options/canonical")), [".gitkeep"])
            self.assertEqual(_git(work, "status", "--porcelain"), "")

    def test_public_push_check_passes_after_scrub(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = self._repo(tmp)
            _write(os.path.join(work, "data/options/canonical/2099-01-01/QQ.csv"), "synthetic-fixture\n")
            _write(os.path.join(work, "data/_ingest/health.json"), '{"ok":2}\n')
            allowed = M.prepare_public_push(work, True)
            dirty = [p for st, p in P.iter_porcelain(work)]
            unexpected = [p for st, p in P.iter_porcelain(work)
                          if p not in allowed and st != "??" and not P.path_owned(p, M.OWNED)]
            self.assertEqual(unexpected, [], dirty)

    def test_scrub_without_gitkeep_removes_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = os.path.join(tmp, "w")
            _write(os.path.join(work, "data/options/canonical/2099-01-01/QQ.csv"), "synthetic-fixture\n")
            M.scrub_licensed(work)
            self.assertFalse(os.path.exists(os.path.join(work, "data/options/canonical")))


class VerifyComparesPrivateCopies(unittest.TestCase):
    def test_verify_matches_private_copies_not_public_projection(self):
        full = '{"walls":[{"pair":"QQ/ZZ"}],"x":1}\n'
        public = '{"x":1}\n'
        with tempfile.TemporaryDirectory() as tmp:
            work = os.path.join(tmp, "work")
            clone = os.path.join(tmp, "clone")
            os.makedirs(os.path.join(clone, ".git"))
            for name in ("brief.json", "state.json"):
                _write(os.path.join(work, "data/alerts", name), public)
                _write(os.path.join(work, "data/alerts/private", name), full)
                _write(os.path.join(clone, "data/alerts", name), full)
            args = PD.build_parser().parse_args(["verify", clone, "--rows", M.VERIFY_ROWS, "--workspace", work])
            self.assertEqual(PD.cmd_verify(args, ""), 1)  # el path público proyectado difiere por diseño
            vws = os.path.join(tmp, "vws")
            self.assertEqual(len(M.verify_workspace(work, vws)), 2)
            args = PD.build_parser().parse_args(["verify", clone, "--rows", M.VERIFY_ROWS, "--workspace", vws])
            self.assertEqual(PD.cmd_verify(args, ""), 0)

        with tempfile.TemporaryDirectory() as tmp:
            work = os.path.join(tmp, "work")
            clone = os.path.join(tmp, "clone")
            os.makedirs(os.path.join(clone, ".git"))
            _write(os.path.join(work, "data/alerts/brief.json"), public)
            _write(os.path.join(work, "data/alerts/private/state.json"), full)
            _write(os.path.join(clone, "data/alerts/brief.json"), public)
            _write(os.path.join(clone, "data/alerts/state.json"), full)
            vws = os.path.join(tmp, "vws")
            self.assertEqual(M.verify_workspace(work, vws),
                             {"data/alerts/brief.json": "public", "data/alerts/state.json": "private"})
            args = PD.build_parser().parse_args(["verify", clone, "--rows", M.VERIFY_ROWS, "--workspace", vws])
            self.assertEqual(PD.cmd_verify(args, ""), 0)

    def test_run_wires_verify_to_private_copies(self):
        src = (ROOT / "vps/metals_vps.py").read_text(encoding="utf-8")
        run = src[src.index("def run("):]
        self.assertIn("verify_workspace(workdir, vws)", run)
        self.assertIn('"--workspace", vws', run)
        self.assertLess(run.index("vws = "), run.index('"--rows", VERIFY_ROWS'))


if __name__ == "__main__":
    unittest.main()
