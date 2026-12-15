# Protected Django lab

**Not enabled by this PR.** Do not queue a credentialed run until the following
owners have signed off. A local test, successful build, or skipped Azure stage
is not evidence of live sign-in.

### One-time checklist (repeat separately for each repository)

| Owner | Verify existing resource before creating anything |
|---|---|
| Tenant / application owner | In an isolated workforce lab, use a single-tenant **Web** registration with exactly `http://localhost:5000/getAToken` for this test (case, port, path, no trailing slash). No SPA, implicit grant or public-client flow. Use Microsoft Graph **delegated** `User.Read` and the normal OIDC sign-in scopes; no application permissions or service principal substitute for the user. Reuse an approved compatible registration in the same boundary. No separate API or Azure database is needed. |
| Lab identity owner | Use a dedicated, minimally privileged lab user, assigned to the app if required. Record its expected object ID privately. Verify the approved user consent and that the tenant permits this ordinary browser authorization-code flow. The driver supports the Microsoft-hosted username/password form; MFA, federation, consent or conditional-access prompts it cannot complete are blockers. Do **not** disable MFA, grant admin consent, automate approval, or change tenant policy. |
| Secret custodian | Create/reuse a protected same-boundary Key Vault-backed variable group (or equivalent Azure DevOps secret group). Mark **all six** values secret: `LabTenantId`, `LabClientId`, `LabClientSecret`, `LabUsername`, `LabPassword`, `LabUserObjectId`. Use a read-only service connection restricted to that vault and this pipeline. Verify by metadata/expiry, not by printing values. Never use a GitHub App publishing credential here. |
| Pipeline administrator | Install `ci/azure-pipelines-sample-e2e.yml` and `ci/lab/` from a reviewed commit in a **separate private controls repository**, not the sample/fork or its PR merge ref. Protect `refs/heads/main`, require independent review, disable self-approval/bypass, restrict queue/edit/admin and queue-time variable overrides, and disable automatic PR and CI triggers. Disable debug logging/tracing. Only the trusted status service or operator may queue. |
| Resource owners | Create/reuse one definition per boundary. Bind **only** its environment, isolated ephemeral Linux pool and variable group, named `identity-django-Azure-Samples` upstream or `identity-django-hossnrabbit` in the fork. Never authorize both sets to the same definition/identity. On protected resources **outside YAML**, restrict pipeline permissions, require branch control for protected controls `refs/heads/main` (fail on unknown) and independent approval of the exact repository/PR/head SHA and control commit. Do not allow open access or queueing arbitrary alternate YAML against secrets. |
| Agent owner | Use a freshly imaged single-use Linux agent with loopback port 5000 free, no `.env`, ambient cloud credentials, persisted git credentials, log agents capturing browser/HTTP bodies or shared workspaces. Preinstall Git, Python 3, `/opt/identity-lab/sample-python` (approved sample runtime, use 3.8 floor where permitted), `/opt/identity-lab/driver/bin/python` (supported Python with reviewed, pinned Playwright and its matching Chromium/browser dependencies). Limit egress to GitHub for read-only fetching, Entra sign-in/CDNs and Microsoft Graph. Browser and sample must run without privileged host access. If EOL Python is not allowed, record the floor as blocked; don't imply that a newer runtime proves it. |

These are checks, not a provisioning script. Record the existing resource IDs,
owners, versions and expiry in the private control inventory; reuse matches,
stop on mismatch, request owner approval for missing/privileged resources.
Never copy an upstream app key, user/session or vault to a fork; only
`Azure-Samples/ms-identity-python-webapp-django` and
`hossnrabbit/ms-identity-python-webapp-django` are recognized. A cross-repo
draft PR is **not eligible** for the upstream credentialed run.

### Admit and run one revision

1. Review the entire executable PR revision and dependency provenance, not
   merely the YAML diff. Require passing credential-free tests. Capture
   `owner`, same-repository open PR targeting `main`, full lowercase 40-hex
   **head** SHA, controls commit, Python version and wheel provenance. Do not
   admit an unreviewed PR, an artifact from a PR job, or `refs/pull/*/merge`.
2. In a **secret-free** build for that exact Linux/Python ABI, fetch the PR
   head, verify `git rev-parse HEAD`, resolve its full `requirements.txt`
   (including Django extras) and build wheels with `python -m pip wheel -r
   requirements.txt --wheel-dir wheels`. For Git dependencies verify the exact
   archive/commit and source evidence first; a moving release branch alone is
   insufficient. Record exact downloaded source hashes, configure the reviewed
   source as an immutable archive/local input for the wheel build, and stop if
   upstream source or required runtime doesn't match. Run `pip check` and the
   sample tests in a fresh venv installed from those wheels.
3. Review and retain this immutable wheel set on the agent image at
   `/opt/identity-lab/wheels`. In the controls repo create
   `approved/<owner>/<head-sha>/pr-number` (decimal PR number),
   `requirements.sha256` (`sha256sum requirements.txt | cut -d' ' -f1`) and
   `requirements.lock` (one `name==version --hash=sha256:<wheel hash>` per
   wheel, including transitive deps; obtain hashes with `python -m pip hash
   wheels/*.whl`). Use only pinned package names/hashes, no index options,
   paths, URLs or editable requirements. Independent review of this admission
   record authorizes that exact revision and resolved code, not future heads.
4. Queue the fixed pipeline definition on protected controls `main`, passing
   `owner`, `prNumber`, `reviewedSha` only. Approve only the matching run. The
   preflight reads public PR metadata without credentials, fetches its head
   ref, verifies the exact SHA again, and installs the approved wheels offline.
   The trusted driver uses the candidate's actual settings, decorators, URLconf
   and templates with a loopback-only WSGI server, in-memory cache sessions and
   disposable SQLite settings. Chromium starts at Django `/call_api`, observes
   the tenant/client/scope/redirect in the authorization request and the same
   state at the registered callback. Only a rendered Graph `/me` JSON result
   with the expected user object ID satisfies the final case.
5. In Azure Tests require all **three** JUnit cases (`django-start`,
   `delegated-sign-in-and-callback`, `graph-me-through-django`), no skips or
   failures. Default results are failing until the driver replaces them. No
   tokens, usernames, profile data, HTTP bodies, callback query strings,
   browser traces, screenshots, dumps or raw server logs may be published.

### Exact-head GitHub status: external setup and acceptance test

The Azure build's `Build.SourceVersion` is the **controls** commit. The Azure
Pipelines GitHub integration's automatic check on that commit is **not** the
required PR check. The lab job must not receive a GitHub write token.

* The integration owner must install a separate repository-scoped GitHub
  status reporter (Metadata read, Pull requests read, Commit statuses write;
  no contents write or PR write). Configure a trusted external coordinator
  with read/queue rights on **only** the correct Azure definition and a trusted
  Azure build-completion event or authenticated polling connection. Neither
  the sample nor the lab agent holds its credentials. Require the context
  `identity-django/protected-live` from the expected GitHub App in branch
  protection. Deny bypass and publication from untrusted workflows.
* On an eligible head, independently read PR metadata from GitHub. Persist
  `(repository, PR, head SHA, controls commit, pipeline definition, run ID)`,
  post `pending` via `POST /repos/{owner}/{repo}/statuses/{head_sha}`, and
  queue that immutable tuple. Use an allowlisted Azure build URL as
  `target_url`. Validate source and signature of notifications and reread the
  Azure run (definition, branch, revision, parameters, timeline, test count
  and results); never trust a callback payload or candidate-supplied URL.
* Only a **succeeded**, executed protected deployment with 3/3 expected
  passing tests may post `success`. Test/setup failures post `failure`;
  rejected approval, timeout, skipped stage, cancellation, missing results,
  failure to queue or disappearance of a run post `error`. Reconcile pending
  rows with a deadline/watchdog even if no stage or completion hook ran.
  Serialize attempts per head; late events must not overwrite newer attempts.
  Always target the stored SHA; if the head moved, do not transfer a result
  to the new SHA. Require a fresh review/run and its own status.
* Before enabling: on an approved disposable same-repo fork PR verify pending
  then success on its **head**, checking reporter identity, target URL, JUnit
  results and SHA via GitHub. Exercise a controlled assertion failure and
  cancel/reject an attempt before the job starts; verify terminal non-success
  on the same SHA. Advance the PR and verify old success cannot satisfy it.
  Record run/PR URLs, SHAs and observed states. Until these are independently
  verified, the status integration and live gate are **BLOCKED**.

After each run destroy the agent/profile/workspace; retain only sanitized
results with bounded retention. Rotate client/user credentials via their owner
before expiry or on suspected exposure and validate the new version before
revocation. For retirement revoke the reporter/pipeline permissions, remove
admissions and dispose only of test-owned registrations/users/credentials.
Do not delete shared resources.

References: [Azure Pipelines approvals and branch control](https://learn.microsoft.com/azure/devops/pipelines/process/approvals),
[Graph delegated `/me`](https://learn.microsoft.com/graph/api/user-get),
[GitHub commit statuses](https://docs.github.com/rest/commits/statuses).
