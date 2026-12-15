# Continuous Integration

The GitHub Actions workflow runs for pushes, pull requests, manual runs and a
weekly advisory check. It uses read-only repository permissions and does not
receive production secrets or deploy anything. The repository needs a GitHub
remote and Actions enabled before it can run there. Branch protection is a
separate repository setting and must be configured to require the desired checks.

Each Python service is installed separately because each uses the top-level
`app` package. CI runs Ruff 0.15.18, pytest, pip check and pip-audit. The API and
notifications worker run against temporary PostgreSQL and Redis containers,
after Alembic migrations are applied to the temporary database.
The API and worker configuration under `.github/ci/` contains fake credentials
for disposable test resources only. It must never be used for deployment.

The Mini App uses Node 24 and `npm ci`, then checks npm advisories, runs its
tests and lint, and builds the production bundle. npm audit reports high and
critical advisories as failures. Python packages currently have version ranges,
not lockfiles: CI audits the versions it freshly installs, which may differ from
existing deployed environments. Dependency scans detect published advisories;
they are not a complete security audit.

The audit checks are intentionally blocking. They cannot audit our own
application code as a published PyPI package. Updating source dependency
constraints does not update already-running environments; rebuild or update
those environments before relying on the fixes.

Before launch, add production images and a deployment pipeline separately,
test database restoration, configure the reverse proxy and verify the full
Telegram order flow. See `docs/backend-launch-follow-up.md`.
