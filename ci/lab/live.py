"""Drive the reviewed Django app. Never serialize browser/application output."""
import argparse
import json
import os
from pathlib import Path
import secrets
import select
import subprocess
import sys
import time
from urllib.parse import parse_qs, urlsplit
from uuid import UUID
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
ORIGIN = "http://localhost:5000"
CALLBACK = ORIGIN + "/getAToken"
GRAPH = "https://graph.microsoft.com/v1.0/me"
LOGIN = "https://login.microsoftonline.com"
CASES = ("django-start", "delegated-sign-in-and-callback", "graph-me-through-django")


def report(path, passed):
    suite = ET.Element("testsuite", name="protected-lab", tests=str(len(CASES)),
                       failures=str(len(CASES) - len(passed)))
    for label in CASES:
        case = ET.SubElement(suite, "testcase", classname="live", name=label)
        if label not in passed:
            ET.SubElement(case, "failure", message="Not completed; see lab checklist")
    path.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(suite).write(path, encoding="utf-8", xml_declaration=True)


def required(name):
    value = os.environ[name]
    if not value.strip() or value.startswith("$("):
        raise ValueError("Missing protected configuration")
    return value


def check(ok):
    if not ok:
        raise ValueError("Lab assertion failed")


def browser_test(tenant, client_id, passed):
    from playwright.sync_api import sync_playwright

    authorize_states = set()
    callbacks = []

    def observe(request):
        if not request.is_navigation_request():
            return
        url = urlsplit(request.url)
        query = parse_qs(url.query)
        if (url.scheme == "https" and url.netloc == "login.microsoftonline.com"
                and url.path.lower() == f"/{tenant}/oauth2/v2.0/authorize"
                and query.get("client_id") == [client_id]
                and query.get("redirect_uri") == [CALLBACK]
                and "user.read" in query.get("scope", [""])[0].lower().split()
                and query.get("state")):
            authorize_states.add(query["state"][0])
        elif (url._replace(query="", fragment="").geturl() == CALLBACK
              and query.get("code") and query.get("state", [None])[0] in authorize_states):
            callbacks.append(True)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(30000)
        page.on("request", observe)
        page.goto(ORIGIN + "/call_api", wait_until="commit")
        for selector, name in (('input[name="loginfmt"]', "LAB_USERNAME"),
                               ('input[name="passwd"]', "LAB_PASSWORD")):
            field = page.locator(selector)
            field.wait_for()
            check(authorize_states and page.url.startswith(LOGIN + "/"))
            field.fill(required(name))
            page.locator('input[type="submit"]:visible, button[type="submit"]:visible').first.click()
        # Decline "Stay signed in?" if offered. Never approve MFA or consent.
        deadline = time.monotonic() + 60
        while not callbacks and time.monotonic() < deadline:
            if page.url.startswith(LOGIN + "/") and page.locator("#idBtn_Back").is_visible():
                page.locator("#idBtn_Back").click()
            page.wait_for_timeout(200)
        check(callbacks)
        page.wait_for_url(ORIGIN + "/call_api")
        passed.append(CASES[1])
        profile = json.loads(page.locator("pre").inner_text())
        check(UUID(profile["id"]) == UUID(required("LAB_USER_OBJECT_ID")))
        passed.append(CASES[2])


def run(candidate, python, passed):
    tenant = str(UUID(required("LAB_TENANT_ID")))
    client_id = str(UUID(required("LAB_CLIENT_ID")))
    # Explicit environment: never pass browser credentials, build tokens or
    # ambient dotenv settings to the sample or its dependencies.
    check(not (candidate / ".env").exists())
    env = {**{k: os.environ[k] for k in ("PATH", "HOME", "LANG") if k in os.environ},
           "DJANGO_SETTINGS_MODULE": "lab_settings", "SECRET_KEY": secrets.token_hex(32),
           "CLIENT_ID": client_id, "CLIENT_SECRET": required("LAB_CLIENT_SECRET"),
           "AUTHORITY": f"{LOGIN}/{tenant}", "REDIRECT_URI": CALLBACK,
           "ENDPOINT": GRAPH, "SCOPE": "User.Read"}
    process = subprocess.Popen([python, "-B", str(HERE / "serve.py")], env=env, cwd=candidate,
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        check(select.select([process.stdout], [], [], 40)[0] and process.stdout.readline() == b"READY\n")
        passed.append(CASES[0])
        browser_test(tenant, client_id, passed)
    finally:
        process.kill()
        process.wait(timeout=10)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--initialize", action="store_true")
    parser.add_argument("--candidate", type=Path)
    parser.add_argument("--python")
    args = parser.parse_args()
    passed = []
    report(args.report, passed)
    if args.initialize:
        return 0
    completed = False
    try:
        run(args.candidate, args.python, passed)
        completed = True
    except Exception:
        # Exception messages, page URLs, command lines and HTML may contain
        # authorization codes, credentials, tenant identifiers or Graph PII.
        if tuple(passed) == CASES:
            passed.pop()
    report(args.report, passed)
    for label in CASES:
        print(f"{label}: {'PASS' if label in passed else 'FAIL / NOT COMPLETED'}")
    return int(not completed or tuple(passed) != CASES)


if __name__ == "__main__":
    sys.exit(main())
