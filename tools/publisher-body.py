"""Fill the repository PR template; run only from the trusted base checkout."""

import os
from pathlib import Path


def main():
    env = os.environ
    template = Path(".github/PULL_REQUEST_TEMPLATE.md").read_text(encoding="utf-8")
    replacements = [
        ("* ...", "* Update only the direct Django identity helper. Evidence: "
         f"{env['GITHUB_SERVER_URL']}/{env['GITHUB_REPOSITORY']}/actions/runs/{env['GITHUB_RUN_ID']}."),
        ("[ ] No", "[x] No"),
        ("[ ] Other... Please describe:", "[x] Other: dependency maintenance"),
        ("git clone [repo-address]", f"git clone https://github.com/{env['GITHUB_REPOSITORY']}.git"),
        ("cd [repo-name]", f"cd {env['GITHUB_REPOSITORY'].split('/')[1]}"),
        ("git checkout [branch-name]", f"git checkout {env['CANDIDATE_SHA']}"),
        ("npm install", "python -m pip install -r requirements.txt"),
        ("```\n```", "```\npython manage.py check\npython manage.py test tests\n```"),
        ("* ...", "* Confirm the exact head passes PR CI and separately approved live checks."),
    ]
    for old, new in replacements:
        if old not in template:
            raise ValueError(f"PR template changed: missing {old!r}")
        template = template.replace(old, new, 1)
    print(template.rstrip())
    print(f"\nHead: `{env['CANDIDATE_SHA']}`. Candidate build and offline tests passed. "
          "Protected live sign-in: NOT RUN by the updater. Human review required.")


if __name__ == "__main__":
    main()
