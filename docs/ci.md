# Continuous integration

The `CI` workflow runs on PR creation, new PR commits, reopening, and marking a
PR ready for review, plus pushes to `main` and manual dispatch. It tests the
normal GitHub PR merge checkout with read-only repository permissions, no stored
checkout credentials, and no production secrets. Older runs for the same PR
are cancelled. Both jobs have a 15-minute timeout.

## Checks

| Job | Environment | Checks |
| --- | --- | --- |
| Frontend typecheck and regression tests | Node 24, pnpm 9.15.9 | Frozen lockfile install, `tsc --noEmit`, all Vitest tests, Next.js build, generated route type check |
| Backend isolated pytest | Python 3.12 (matching the Dockerfile) | Existing requirements plus pytest-socket, all independent pytest regressions |

The frontend package manager is pinned in `frontend/package.json`. The pnpm
store cache uses `frontend/pnpm-lock.yaml`; pip caching includes both requirements
files. Action implementations are pinned to verified release commit SHAs.
Vitest and pytest JUnit reports are uploaded for 14 days even when tests fail.
Pytest prints skip reasons, so skipped integration checks are not reported as
passing tests. Typecheck and Vitest failures both fail the job; a type error does
not prevent Vitest from reporting its own results.

The build uses `.next-dev`, which is already included in the base branch's
TypeScript configuration. A second typecheck includes the generated route
types. CI also fails if Next.js silently rewrites `tsconfig.json`.

## Backend isolation

`tests.ci_environment` is an explicit pytest plugin loaded **before** conftest
and application imports. It overrides inherited database/model/export paths,
provider credentials and proxy settings for that process only. Every run gets
a fresh temporary SQLite database, an empty original-model directory, a separate
registered-model directory and temporary exports. Cleanup removes that directory.
The plugin does not modify application settings files or production code.

CI uses mock providers, disables background monitors, demo seeding and disk
caching, and replaces the Redis client with the existing in-memory cache path.
`pytest-socket` blocks network sockets (Unix sockets remain available for async
event loops); the plugin also blocks curl_cffi HTTP requests used by yfinance,
which bypass Python's socket implementation. Network boundaries in unit tests
must be mocked. The SEC parser regression explicitly enables its SEC setting
while mocking both HTTP boundaries, independent of the developer's config.

Excluded coverage is intentional and visible:

- Three social-provider tests marked `live_network` are deselected. They require
  real websites and are not part of deterministic PR validation.
- Original-workbook integration tests skip when the deliberately empty model
  directory contains no user workbooks. Synthetic-workbook, DCF, export, API,
  news and provider regression tests still run. Passing CI does not validate
  the user's current portfolio, investment assumptions or original Excel files.
- Browser/live-server scripts and actual PostgreSQL/Redis deployments are outside
  this initial CI baseline.

## Reproduce locally

With Node 24 and pnpm 9.15.9 installed:

```sh
cd frontend
pnpm install --frozen-lockfile
pnpm typecheck
pnpm test
NEXT_TELEMETRY_DISABLED=1 NEXT_DIST_DIR=.next-dev pnpm build
pnpm typecheck
git diff --exit-code -- tsconfig.json
```

From the repository root, using Python 3.12:

```sh
cd backend
python -m venv .venv
.venv/bin/python -m pip install -r requirements-ci.txt
.venv/bin/python -m pytest -p tests.ci_environment \
  --disable-socket --allow-unix-socket --strict-markers \
  -m "not live_network" -ra
```

Do not run `make setup`, database initialization, or workbook recalculation
scripts as part of CI. The isolated command needs no `.env`, API keys, Redis,
PostgreSQL service, or original investment files. Ordinary pytest runs without
the CI plugin retain their existing integration-test configuration.

## PR #1 scope

As reviewed on 2026-10-30, `main` was `e4f914573c9251e1d30e43b53467726735a10c7d`
and PR #1 was `59657a3c1611a57915ccd900609154334f04cef8`. PR #1 changes only
`frontend/tsconfig.json`, adding `.next-test/types/**/*.ts`. The CI PR is based
on `main` and does not include or merge that separate configuration change.

The news-driven assumption suggestions and management-guidance-based Forward
P/E tracking described as future work in PR #1 are not implemented by either
PR. Existing news, guidance and valuation modules in `main` should not be
confused with completion of those proposed enhancements.

Adding this workflow does not retroactively attach checks to the old PR #1
commit. After the CI PR is reviewed and merged, update/rebase PR #1 onto `main`
and push to trigger its own checks. No merge, branch protection, or automatic
merge setting is changed by this PR.
