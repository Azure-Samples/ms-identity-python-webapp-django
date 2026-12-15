"""Verify the approval record and fetch the matching first-party PR head."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.request import urlopen

OWNERS = ("Azure-Samples", "hossnrabbit")
SAMPLE = "ms-identity-python-webapp-django"


def verify(owner, number, sha, approval_root, destination):
    if (owner not in OWNERS or not re.fullmatch(r"[1-9][0-9]{0,9}", number)
            or not re.fullmatch(r"[a-f0-9]{40}", sha)):
        raise ValueError("Invalid run coordinates")
    record = approval_root / owner / sha
    if (record / "pr-number").read_text().strip() != number:
        raise ValueError("No matching protected review record")
    repo = f"{owner}/{SAMPLE}"
    with urlopen(f"https://api.github.com/repos/{repo}/pulls/{number}", timeout=20) as r:
        pr = json.load(r)
    if not (pr["number"] == int(number) and pr["state"] == "open"
            and pr["base"]["ref"] == "main" and pr["head"]["sha"] == sha
            and all(pr[side]["repo"]["full_name"].lower() == repo.lower()
                    for side in ("base", "head"))):
        raise ValueError("Not the current approved same-repository head")
    destination.mkdir()
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=destination,
                                       stderr=subprocess.DEVNULL).decode().strip()
    git("init", "--quiet")
    git("fetch", "--quiet", "--depth=1", "--no-tags", f"https://github.com/{repo}.git",
        f"refs/pull/{number}/head")
    if git("rev-parse", "FETCH_HEAD") != sha:
        raise ValueError("PR moved during fetch")
    git("checkout", "--quiet", "--detach", sha)
    if git("rev-parse", "HEAD") != sha:
        raise ValueError("Unexpected checkout")


if __name__ == "__main__":
    try:
        verify(os.environ["OWNER"], os.environ["PR_NUMBER"], os.environ["REVIEWED_SHA"],
               Path("approved"), Path(os.environ["CANDIDATE_DIR"]))
    except Exception:
        sys.exit("Review record, PR identity or exact-SHA checkout check failed.")
