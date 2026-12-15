# Maintaining the Django sample

The inventory baseline is upstream `main` at `3a3a5bcd587c3eba12ba624b860627f7a5528442`.
There is one Django project, one requirements file, no lockfile, no maintenance
agent, and an existing CodeQL workflow. `manage.py` is the entry point; tox's
default command starts a development server and is not a terminating CI check.
The [reference design](https://github.com/Azure-Samples/active-directory-aspnetcore-webapp-openidconnect-v2/tree/6d7240ee0aebf52c260a26e65c6d212d643468f1)
informed the split between candidate validation, App publication and protected
live testing. Its .NET projects, build commands and repair controller do not apply.

| Sample / scenario | Dependency and feed | Runtime / OS | Check | Expected behavior | Resource / coverage |
|---|---|---|---|---|---|
| Django bootstrap | `ms_identity_python[django]`, [official GitHub source](https://github.com/Azure-Samples/ms-identity-python) | Python 3.8+ / Linux | `python manage.py check`, migrations | App loads; disposable session DB initializes | No Azure resources / build |
| Same app: anonymous, signed in, callback, API and logout | Same | Same | Django client tests in `tests/test_views.py` | Real routes and templates, controlled identity and HTTP responses | Local test sessions / mock |
| Workforce Entra sign-in and delegated API | Same | Linux lab runner | [Protected lab procedure](lab.md) | Browser completes registered callback, application displays the lab user's Graph `/me` result | Isolated web registration and user / protected live only |
| External ID, External ID custom domain, B2C (sign-in/out and API) | Same | Same app | Shared build and view tests only | Provider and policy behavior **not** demonstrated by mocks | Deferred: require separate customer tenants, custom domain or B2C flows and consent |

`python-dotenv` and `requests` are not identity libraries; Django and MSAL are
transitive dependencies. Do not pin them independently, switch the helper to a
similarly named PyPI package, or rewrite sample environment files. No App Service,
Azure database, secondary API registration, or new paid resource is needed.

## Trust and publication

Dispatch **Maintenance update** on the default branch. The repository and branch
are derived from the event, never supplied as a push target. The updater does
not approve, merge, or fix failed tests. A blocked run is actionable evidence:
review the feed, runtime constraints or CI failure and start a fresh run only
after resolving it. A runtime drop requires a separately reviewed migration
covering the README, tests and CI; the updater may not skip the old runtime.

The repository owner must protect the default branch and the `maintenance-publisher`
Actions environment (default branch only, required reviewers, no self-approval).
Place `MAINTENANCE_APP_CLIENT_ID` (variable) and `MAINTENANCE_APP_PRIVATE_KEY`
(secret) **only** in that environment. Never make the key a repository-wide
secret. Verify in GitHub App settings that `id4s-sample-maintenance-automation`
is installed on the intended upstream repository with Contents and Pull requests
write, Metadata read. An App profile or a repository variable is not proof of
installation. The publisher checks the minted App identity before any write.
Use Actions-hosted ephemeral runners. Only the publisher can mint an installation
token; it reconstructs the tested manifest from trusted inputs, not executable
candidate artifacts. No PAT, App key export, or `GITHUB_TOKEN` write fallback.
App-created PRs trigger normal PR CI. Leave fork-PR secret and write-token
settings disabled.

The planner resolves the helper's documented Django installation channel to
an immutable source SHA. It verifies version declaration, release commit,
distribution metadata, Django extra, ancestry and Python floor; it does not
execute helper code to discover a version. The plan JSON records both source
commits and the feed revision. If there is a verified newer version, the only
allowed edit is the matching archive URL in `requirements.txt`. PR and
pre-publication CI cover Python 3.8 through 3.15. To reproduce the offline
checks in a fresh environment:

```sh
python -m pip install -r requirements.txt
python -m pip check
DJANGO_SETTINGS_MODULE=tests.settings python manage.py check
bash ci/test-offline.sh /tmp/django-test-reports
```

## Fork rehearsal (after opening the upstream **draft**)

1. Record the draft head. A maintainer independently reviews the implementation,
   then places that reviewed revision on the authorized fork's default branch;
   record both SHAs and any fork-only delta. Never merge upstream to run a test.
2. The only test destination is `hossnrabbit/ms-identity-python-webapp-django`.
   Set its repository variable `MAINTENANCE_FORK_TEST` to `true`. Install a
   **separate fork-only App** `id4s-sample-maintenance-automation-fork` with
   access only to this fork. Use its own protected environment, private key and
   client ID under the same variable/secret names, and a separately approved
   fork lab. A second key for an App with upstream access is **not** isolation.
3. On reviewed fork `main`, test an already-current helper revision. Dispatch
   once; expect a skip, no branch or PR. Then review a baseline with just the
   direct helper deliberately set to an older compatible release. Dispatch on
   that revision; expect a second, App-authored PR with both head and base in
   the fork. Dispatch again with that PR open; expect overlap skip.
4. Record the three run URLs, baselines, candidate SHA, PR URL/author, checks
   and live result on that exact head (including terminal failures). Update the
   upstream draft. Leave it unmerged. Restore only the disposable fork fixture
   via a normal reviewed commit; close only the rehearsal PR and remove its
   branch after evidence is saved. Lab owners rotate/revoke disposable access.
   Missing review, isolation, credentials, approvals, or status integration is
   **BLOCKED**, not a reason to run unreviewed code with secrets.
