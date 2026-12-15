import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import reviewed


class ReviewedCheckoutTests(unittest.TestCase):
    repo = "hossnrabbit/ms-identity-python-webapp-django"
    sha = "a" * 40

    def check_head(self, head_repo, fetched):
        body = {"number": 7, "state": "open",
                "base": {"ref": "main", "repo": {"full_name": self.repo}},
                "head": {"sha": self.sha, "repo": {"full_name": head_repo}}}
        with patch.object(Path, "read_text", return_value="7\n"), \
                patch.object(Path, "mkdir"), \
                patch.object(reviewed, "urlopen", return_value=io.BytesIO(json.dumps(body).encode())), \
                patch.object(reviewed.subprocess, "check_output",
                             side_effect=[b"", b"", fetched.encode(), b"", self.sha.encode()]) as git:
            reviewed.verify("hossnrabbit", "7", self.sha, Path("approved"), Path("candidate"))
            return [call.args[0] for call in git.call_args_list]

    def test_only_exact_head_is_checked_out(self):
        calls = self.check_head(self.repo, self.sha)
        self.assertIn(["git", "checkout", "--quiet", "--detach", self.sha], calls)

    def test_rejects_cross_boundary_head(self):
        with self.assertRaisesRegex(ValueError, "same-repository"):
            self.check_head(self.repo.replace("hossnrabbit", "Azure-Samples"), self.sha)

    def test_rejects_moved_head(self):
        with self.assertRaisesRegex(ValueError, "moved"):
            self.check_head(self.repo, "b" * 40)
