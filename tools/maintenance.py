"""Discover and apply narrowly scoped updates to the Django identity helper."""

import argparse
import ast
import base64
import configparser
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import quote


SOURCE = "Azure-Samples/ms-identity-python"
MANIFEST = "requirements.txt"
PREFIX = "ms_identity_python[django] @ https://github.com/" + SOURCE.lower() + "/archive/"
SHA = r"[0-9a-f]{40}"
MINOR = r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
VERSION = MINOR + r"\.(?:0|[1-9][0-9]*)"


class Blocked(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise Blocked(reason)


def command(*args):
    # Never relay response bodies, git credential errors, or arbitrary PR text.
    proc = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90)
    require(proc.returncode == 0, "{} read failed".format(args[0]))
    return proc.stdout


def api(path, pages=False):
    flags = ["--paginate", "--slurp"] if pages else []
    value = json.loads(command("gh", "api", "--hostname", "github.com", *flags, path))
    if pages:
        require(isinstance(value, list) and all(isinstance(p, list) for p in value),
                "incomplete pagination")
        return [row for page in value for row in page]
    return value


def manifest_ref(text):
    lines = [line for line in text.splitlines()
             if re.match(r"(?i)^\s*ms[-_.]+identity[-_.]+python\b", line)]
    require(len(lines) == 1, "expected exactly one direct identity dependency")
    match = re.fullmatch(re.escape(PREFIX) + "(refs/heads/" + MINOR + "|" + SHA + r")\.zip",
                         lines[0])
    require(match, "unrecognized identity pin; manual review required")
    return match.group(1)


def version_key(text):
    require(isinstance(text, str) and re.fullmatch(VERSION, text), "unsupported stable version")
    return tuple(map(int, text.split(".")))


def source_file(commit, file):
    blob = api("repos/{}/contents/{}?ref={}".format(SOURCE, file, commit))
    require(blob["type"] == "file" and blob["encoding"] == "base64", "missing source metadata")
    return base64.b64decode(blob["content"]).decode("utf-8-sig")


def source_metadata(commit):
    require(re.fullmatch(SHA, commit), "expected an immutable source commit")
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read_string(source_file(commit, "setup.cfg"))
    require(re.sub(r"[-_.]+", "-", cfg["metadata"]["name"].lower()) == "ms-identity-python"
            and cfg["metadata"]["version"].strip() == "attr: identity.__version__",
            "distribution or version declaration changed")
    require(re.search(r"(?im)^\s*django\s*(?:[<>=!~;]|$)", cfg["options.extras_require"]["django"]),
            "missing Django extra")
    init = ast.parse(source_file(commit, "identity/__init__.py"))
    require(any(isinstance(n, ast.ImportFrom) and n.level == 1 and n.module == "version"
                and any(a.name == "__version__" and not a.asname for a in n.names)
                for n in init.body), "unverified version import")
    tree = ast.parse(source_file(commit, "identity/version.py"))
    values = [ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
              and any(isinstance(t, ast.Name) and t.id == "__version__" for t in n.targets)]
    require(len(values) == 1, "missing or ambiguous version declaration")
    version_key(values[0])
    runtime = cfg["options"]["python_requires"].strip()
    verify_runtime(runtime)
    return {"version": values[0], "commit": commit, "requires_python": runtime}


def verify_runtime(runtime):
    # Conservative proof for every supported version, not just the current runner.
    # Bounds, exclusions and unknown specifiers require a reviewed migration.
    minimum = re.fullmatch(r">=\s*(\d+)\.(\d+)(?:\.(\d+))?", runtime)
    require(minimum and tuple(int(p or 0) for p in minimum.groups()) <= (3, 8, 0),
            "cannot prove Python 3.8+ compatibility; migration review required")


def stable_channel():
    root = "repos/" + SOURCE
    default = api(root)["default_branch"]
    docs_sha = api(root + "/branches/" + quote(default, safe=""))["commit"]["sha"]
    require(re.fullmatch(SHA, docs_sha), "missing upstream documentation commit")
    docs = source_file(docs_sha, "README.md")
    found = re.findall(r'(?im)^\s*pip install "' + re.escape(PREFIX) +
                       r'refs/heads/(' + MINOR + r')\.zip"\s*$', docs)
    require(len(found) == 1, "no unambiguous upstream Django installation channel")
    branches = {b["name"]: b["commit"]["sha"]
                for b in api(root + "/branches?per_page=100", pages=True)
                if re.fullmatch(MINOR, b["name"])}
    channel = found[0]
    require(channel in branches and channel == max(branches, key=lambda b: version_key(b + ".0")),
            "latest version branch is not corroborated by the installation instructions")
    return docs_sha, channel, branches


def verify_ancestry(old, new):
    require(re.fullmatch(SHA, old) and re.fullmatch(SHA, new), "invalid source commit")
    if old != new:
        compare = api("repos/{}/compare/{}...{}".format(SOURCE, old, new))
        require(compare["status"] == "ahead" and compare["merge_base_commit"]["sha"] == old,
                "version line ancestry cannot be verified")


def verify_snapshot(commit, branches, channel=None):
    metadata = source_metadata(commit)
    version = metadata["version"]
    line = version.rsplit(".", 1)[0]
    require((channel is None or channel == line) and line in branches,
            "version metadata does not match the maintenance branch")
    verify_ancestry(commit, branches[line])
    history = api("repos/{}/commits?sha={}&path=identity/version.py&per_page=1".format(SOURCE, commit))
    require(len(history) == 1 and history[0]["commit"]["message"].splitlines()[:1] ==
            ["Identity " + version] and re.fullmatch(SHA, history[0]["sha"]),
            "version declaration lacks a matching upstream release commit")
    metadata.update(channel=line, release="https://github.com/{}/commit/{}".format(
        SOURCE, history[0]["sha"]))
    return metadata


def overlapping_pr(repo):
    for pr in api("repos/{}/pulls?state=open&per_page=100".format(repo), pages=True):
        number = pr["number"]
        require(type(number) is int and number > 0, "invalid open PR number")
        path = "repos/{}/pulls/{}".format(repo, number)
        details = api(path)
        files = api(path + "/files?per_page=100", pages=True)
        require(len(files) == details["changed_files"] and
                pr["head"]["sha"] == details["head"]["sha"], "incomplete or changing PR file list")
        if any(f["filename"] == MANIFEST or f.get("previous_filename") == MANIFEST for f in files):
            return number
    return None


def discover(plan, text):
    ref = manifest_ref(text)
    docs, latest, branches = stable_channel()
    plan["feed"] = "https://github.com/{}/blob/{}/README.md".format(SOURCE, docs)
    if ref.startswith("refs/heads/"):
        channel = ref.rsplit("/", 1)[1]
        require(channel in branches, "current version line is unavailable")
        commit = branches[channel]
    else:
        commit, channel = ref, None
    snapshot = verify_snapshot(commit, branches, channel)
    current = plan["current"] = dict(snapshot, ref=ref)
    target_sha = branches[latest]
    target = plan["target"] = (snapshot if commit == target_sha and snapshot["channel"] == latest
                               else verify_snapshot(target_sha, branches, latest))
    verify_ancestry(commit, target_sha)
    old, new = version_key(current["version"]), version_key(target["version"])
    require(new >= old, "would downgrade the current version")
    if new == old:
        return "skip", "already at the latest stable version"
    overlap = overlapping_pr(plan["repo"])
    if overlap:
        return "skip", "open PR #{} touches {}".format(overlap, MANIFEST)
    return "update", "verified stable release"


def base_text(base):
    require(re.fullmatch(SHA, base), "expected a full base SHA")
    return command("git", "show", base + ":" + MANIFEST).decode("utf-8")


def plan_update(repo, base):
    plan = {"repo": repo, "base": base, "current": None, "target": None, "status": "blocked"}
    try:
        require(re.fullmatch(r"[a-zA-Z0-9_-]+/[a-zA-Z0-9_.-]+", repo), "invalid repository")
        text = base_text(base)
        default = api("repos/" + repo)["default_branch"]
        tip = api("repos/{}/branches/{}".format(repo, quote(default, safe="")))["commit"]["sha"]
        require(tip == base, "default branch advanced or wrong base")
        plan["status"], plan["reason"] = discover(plan, text)
    except Blocked as exc:
        plan["reason"] = str(exc)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, SyntaxError,
            configparser.Error, subprocess.TimeoutExpired):
        plan["reason"] = "missing or malformed dependency, runtime, or repository evidence"
    return plan


def candidate(plan, original):
    require(plan["status"] == "update", "not an update plan")
    ref = manifest_ref(original)
    current, target = plan["current"], plan["target"]
    require(current["ref"] == ref and re.fullmatch(SHA, target["commit"])
            and re.fullmatch(SHA, current["commit"]) and
            (ref == "refs/heads/" + current["channel"] or ref == current["commit"]),
            "candidate does not match manifest")
    old, new = version_key(current["version"]), version_key(target["version"])
    require(new > old and target["commit"] != current["commit"], "invalid candidate direction")
    for item in (current, target):
        verify_runtime(item["requires_python"])
        require(item["channel"] == item["version"].rsplit(".", 1)[0] and
                re.fullmatch(re.escape("https://github.com/" + SOURCE + "/commit/") + SHA,
                             item["release"]), "invalid release evidence")
    return "".join(PREFIX + target["commit"] + ".zip" + line[len(PREFIX + ref + ".zip"):]
                   if line.rstrip("\r\n") == PREFIX + ref + ".zip" else line
                   for line in original.splitlines(keepends=True))


def edit(plan, apply=False):
    base = plan["base"]
    require(command("git", "rev-parse", "HEAD").decode().strip() == base, "checkout is not at base")
    original = base_text(base)
    expected = candidate(plan, original)
    path = Path(MANIFEST)
    require(not path.is_symlink() and path.is_file(), "unsafe manifest type")
    status = command("git", "status", "--porcelain=v1", "-z", "--untracked-files=all")
    if apply:
        require(not status, "apply requires a clean checkout")
        # Match checkout newline conversion, but do not normalize unrelated bytes.
        local = path.read_bytes().decode("utf-8")
        require(local.replace("\r\n", "\n") == original.replace("\r\n", "\n"), "manifest drift")
        path.write_bytes(candidate(plan, local).encode("utf-8"))
    else:
        require(status == b" M requirements.txt\x00", "expected only an unstaged manifest update")
        raw = command("git", "diff", "--raw", "--no-abbrev", base, "--", MANIFEST).split()
        require(raw[:2] == [b":100644", b"100644"], "unexpected manifest mode")
        local = path.read_bytes()
        require(local in (expected.encode(), expected.replace("\r\n", "\n").replace("\n", "\r\n").encode()),
                "manifest differs from exact stable update")
        blob = expected.encode()
        expected_hash = hashlib.sha1(b"blob %d\0" % len(blob) + blob).hexdigest()
        require(command("git", "hash-object", "--path=" + MANIFEST, MANIFEST).decode().strip()
                == expected_hash, "normalized git blob differs from exact update")


def recheck(plan):
    """Verify a clean, single-parent candidate and repeat all remote discovery."""
    base = plan["base"]
    expected = candidate(plan, base_text(base)).encode()
    require(command("git", "show", "-s", "--format=%P", "HEAD").decode().strip() == base,
            "candidate must be one commit directly on the planned base")
    require(not command("git", "status", "--porcelain=v1", "-z", "--untracked-files=all"),
            "candidate checkout is not clean")
    raw = command("git", "diff-tree", "-r", "--raw", "--no-abbrev", "--no-renames", base, "HEAD")
    require(re.fullmatch(rb":100644 100644 [0-9a-f]{40} [0-9a-f]{40} M\trequirements\.txt\n", raw)
            and command("git", "show", "HEAD:" + MANIFEST) == expected, "invalid candidate commit")
    fresh = plan_update(plan["repo"], base)
    if fresh["status"] == "skip" and fresh["reason"].startswith("open PR #"):
        print(fresh["reason"])
        return False
    require(fresh == plan, "plan evidence, open PRs, or default branch changed; replan")
    return True


def action_output(key, flag):
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            print("{}={}".format(key, str(flag).lower()), file=output)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    plan = subs.add_parser("plan")
    for arg, env in (("repo", "GITHUB_REPOSITORY"), ("base", "GITHUB_SHA")):
        plan.add_argument("--" + arg, default=os.environ.get(env), required=not os.environ.get(env))
    plan.add_argument("--out", "--output", required=True)
    for action in ("apply", "validate", "recheck"):
        subs.add_parser(action).add_argument("--plan", required=True)
    args = parser.parse_args(argv)
    if args.action == "plan":
        result = plan_update(args.repo, args.base)
        Path(args.out).write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print("{}: {}".format(result["status"], result["reason"]))
        action_output("ready", result["status"] == "update")
        return int(result["status"] == "blocked")
    try:
        plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
        if args.action == "recheck":
            require(plan["repo"] == os.environ.get("GITHUB_REPOSITORY", plan["repo"])
                    and plan["base"] == os.environ.get("GITHUB_SHA", plan["base"]),
                    "plan differs from publication context")
            action_output("publish", recheck(plan))
        else:
            edit(plan, apply=args.action == "apply")
    except (ValueError, KeyError, TypeError, OSError, subprocess.TimeoutExpired):
        print("Rejected: invalid plan, checkout, or candidate diff", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
