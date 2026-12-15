"""Offline tests for the GitHub-only Django helper update policy."""

import base64
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tools import maintenance as m


OLD, NEW, BASE = "1" * 40, "2" * 40, "3" * 40
REPO = "example/sample"
ORIGINAL = m.PREFIX + "refs/heads/0.9.zip\nrequests>=2,<3\n"


class Feed:
    def __init__(self):
        self.docs = 'pip install "' + m.PREFIX + 'refs/heads/0.10.zip"\n'
        self.runtime = ">=3.8"
        self.version = "0.10.0"
        self.history = "Identity 0.10.0"
        self.origin = "ms-identity-python"
        self.compare = "ahead"
        self.files = []
        self.count = None
        self.sample_base = BASE

    def __call__(self, path, pages=False):
        if path.endswith("/pulls?state=open&per_page=100"):
            assert pages
            return [{"number": 17, "head": {"sha": BASE}}]
        if path.endswith("/pulls/17"):
            return {"changed_files": self.count if self.count is not None else len(self.files),
                    "head": {"sha": BASE}}
        if path.endswith("/pulls/17/files?per_page=100"):
            assert pages
            return self.files
        if path in ("repos/" + REPO, "repos/" + m.SOURCE):
            return {"default_branch": "main"}
        if path.endswith("/branches/main"):
            return {"commit": {"sha": self.sample_base if path.startswith("repos/" + REPO) else BASE}}
        if path.endswith("/branches?per_page=100"):
            assert pages
            return [{"name": n, "commit": {"sha": s}} for n, s in
                    [("main", BASE), ("0.10-dev", BASE), ("0.9", OLD), ("0.10", NEW)]]
        if "/compare/" in path:
            return {"status": self.compare, "merge_base_commit": {"sha": OLD}}
        if "/contents/" in path:
            file, sha = path.split("/contents/")[1].split("?ref=")
            content = {
                "README.md": self.docs,
                "setup.cfg": ("[metadata]\nname = {}\nversion = attr: identity.__version__\n"
                              "[options]\npython_requires = {}\n[options.extras_require]\n"
                              "django =\n    django>=3.2,<6\n").format(
                                  self.origin, self.runtime if sha == NEW else ">=3.8"),
                "identity/__init__.py": "from .version import __version__",
                "identity/version.py": "__version__ = {!r}".format(
                    self.version if sha == NEW else "0.9.2"),
            }[file]
            return {"type": "file", "encoding": "base64",
                    "content": base64.b64encode(content.encode()).decode()}
        if "/commits?sha=" in path:
            msg = self.history if NEW in path else "Identity 0.9.2"
            return [{"sha": OLD, "commit": {"message": msg}}]
        raise AssertionError(path)


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.feed = Feed()
        mock = patch.object(m, "api", side_effect=self.feed)
        self.api = mock.start()
        self.addCleanup(mock.stop)

    def plan(self, text=ORIGINAL):
        with patch.object(m, "base_text", return_value=text):
            return m.plan_update(REPO, BASE)

    def test_discovers_immutable_update_from_branch_or_prior_sha(self):
        for ref in ("refs/heads/0.9", OLD):
            with self.subTest(ref=ref):
                manifest = ORIGINAL.replace("refs/heads/0.9", ref)
                plan = self.plan(manifest)
                self.assertEqual("update", plan["status"], plan)
                self.assertEqual("0.9.2", plan["current"]["version"])
                self.assertEqual("0.10.0", plan["target"]["version"])
                self.assertEqual(manifest.replace(ref, NEW), m.candidate(plan, manifest))

    def test_current_version_skips_without_rewriting(self):
        for ref in ("refs/heads/0.10", NEW):
            self.assertEqual("skip", self.plan(ORIGINAL.replace("refs/heads/0.9", ref))["status"])

    def test_default_branch_and_unknown_origin_rejected(self):
        for manifest in (ORIGINAL.replace("0.9.zip", "main.zip"),
                         ORIGINAL.replace(m.SOURCE.lower(), "someone/identity"),
                         ORIGINAL + "ms-identity-python[django]==1.0\n"):
            self.assertEqual("blocked", self.plan(manifest)["status"])

    def test_latest_must_be_documented_versioned_channel(self):
        for ref in ("main", "0.9", "0.11"):
            self.feed.docs = self.feed.docs.split("refs/heads/")[0] + 'refs/heads/' + ref + '.zip"'
            self.assertEqual("blocked", self.plan()["status"])

    def test_unavailable_or_inconsistent_release_evidence_blocks(self):
        for field, value in (("compare", "diverged"), ("history", "Unreleased snapshot"),
                             ("version", "0.10.0rc1"), ("version", "0.9.3"),
                             ("origin", "identity"), ("runtime", ">=3.9"), ("runtime", ">=3.8,<3.12")):
            with self.subTest(field=field):
                prior = getattr(self.feed, field)
                setattr(self.feed, field, value)
                self.assertEqual("blocked", self.plan()["status"])
                setattr(self.feed, field, prior)
        self.api.side_effect = m.Blocked("gh read failed")
        self.assertEqual("blocked", self.plan()["status"])

    def test_overlap_by_files_including_renames(self):
        self.feed.files = [{"filename": "README.md"}]
        self.assertEqual("update", self.plan()["status"])
        for change in ({"filename": m.MANIFEST},
                       {"filename": "renamed.txt", "previous_filename": m.MANIFEST}):
            self.feed.files = [change]
            plan = self.plan()
            self.assertEqual("skip", plan["status"])
            self.assertIn("#17", plan["reason"])
        self.feed.count = 3001
        self.assertEqual("blocked", self.plan()["status"])

    def test_exact_bounded_git_diff(self):
        plan = self.plan()
        cwd = Path.cwd()
        with tempfile.TemporaryDirectory(dir=cwd) as directory:
            os.chdir(directory)
            try:
                subprocess.run(["git", "init", "-q"], check=True)
                path = Path(m.MANIFEST)
                path.write_bytes(ORIGINAL.encode())
                subprocess.run(["git", "add", m.MANIFEST], check=True, capture_output=True)
                commit = ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                          "-c", "commit.gpgsign=false", "commit", "-qm"]
                subprocess.run(commit + ["base"], check=True)
                plan["base"] = self.feed.sample_base = m.command("git", "rev-parse", "HEAD").decode().strip()
                m.edit(plan, apply=True)
                m.edit(plan)
                extra = Path("unexpected")
                extra.write_text("extra change")
                with self.assertRaises(m.Blocked):
                    m.edit(plan)
                extra.unlink()
                with path.open("ab") as stream:
                    stream.write(b"unexpected==1\n")
                with self.assertRaises(m.Blocked):
                    m.edit(plan)
                path.write_bytes(m.candidate(plan, ORIGINAL).encode())
                subprocess.run(["git", "add", m.MANIFEST], check=True, capture_output=True)
                subprocess.run(commit + ["candidate"], check=True)
                self.assertTrue(m.recheck(plan))
                self.feed.files = [{"filename": m.MANIFEST}]
                self.assertFalse(m.recheck(plan))
                self.feed.sample_base = NEW
                with self.assertRaises(m.Blocked):
                    m.recheck(plan)
            finally:
                os.chdir(cwd)

    def test_rejects_tampered_plan(self):
        for key, value in (("commit", "main"), ("release", "https://example.com"),
                           ("version", "0.8.0"), ("requires_python", ">=3.10")):
            plan = self.plan()
            plan["target"][key] = value
            with self.assertRaises(m.Blocked):
                m.candidate(plan, ORIGINAL)


if __name__ == "__main__":
    unittest.main()
