# Local development and verification

[README](../README.md) · [Architecture](architecture.md) · [Presentation guide](portfolio-demo.md)

Use the VS Code integrated terminal at the project root on macOS. Start Docker Desktop with Compose v2 and have Python 3 available. Docker supplies Node.js, the API runtime and PostgreSQL for the demo. The native tests below need additional tools.

## Choose the right database

Compose sets a fixed default project name, `pantrypal-local`. Copying the folder alone does **not** isolate its database. A Compose project name selects the named database volume. Keep using the same project name, Docker context and local settings for every restart.

### Start a fresh portfolio copy

Start with a clean terminal without exported database or demo variables. Shell values can override the file. Keep the original stack stopped if using the same port.

```sh
test -f .env || python3 scripts/demo_env.py
docker compose -p pantrypal-portfolio config --quiet
docker compose -p pantrypal-portfolio up --build -d --wait
docker compose -p pantrypal-portfolio ps --services --status running
```

Expect `db`, `app` and `nginx`. The [generator](../scripts/demo_env.py) uses [.env.example](../.env.example) and creates a private file with exclusive creation. Copying the empty template by hand leaves required fields blank.

| Setting | Local use |
| --- | --- |
| `DEMO_DB_PASSWORD` | Generated for the local PostgreSQL account |
| `DEMO_ACCESS_SECRET`, `DEMO_REFRESH_SECRET` | Independent signing material generated for the API |
| `DEMO_PASSWORD` | Initial password for the seeded demo account |
| `DEMO_PORT` | Web port on loopback, default 8787 |
| `STORE_EXPIRY_CUTOFF` | Exclusive daily cutoff in Asia/Kolkata. The default allows sales through the expiry date. |

Compose provides the internal database connection, mock payment mode and disabled invitation delivery. Keep settings private. Avoid printing expanded Compose configuration. Changing the file after initialization does not reset stored account passwords.

### Check health, logs and migrations

```sh
curl -fsS http://localhost:8787/health/live
curl -fsS http://localhost:8787/health/ready
docker compose -p pantrypal-portfolio exec -T app alembic current
docker compose -p pantrypal-portfolio logs --tail=30 app
```

Liveness checks the process. Readiness also checks database availability. Expect `0004 (head)` after rebuilding this version. Older images can still show `0003`. Revision 0004 adds a nullable guest mobile field without backfilling previous bills. Inspect logs locally and redact identifiers before sharing.

The startup command above runs `python -m backend.demo` inside the API container. It bootstraps only a blank local database, upgrades to head and skips seeding when the demo user exists. For a new disposable development database, the test runner uses these two migration commands after setting up its isolated environment.

```sh
python -m backend.bootstrap
alembic upgrade head
```

These are **test-runner internals**. Let the runner supply the database settings. Never bootstrap an existing database. If schema validation fails, inspect the selected project, revision and logs before attempting repairs.

### Stop and resume the portfolio stack

```sh
docker compose -p pantrypal-portfolio stop
docker compose -p pantrypal-portfolio up -d --wait
```

Keep the named volume and original settings together. Stopping preserves data. Avoid volume removal, pruning and Docker Desktop factory resets. For a persistence check, record one bill number privately, restart and open the same bill in Billing without submitting it again.

## Automated checks on macOS

Use Python 3.13, Node.js 22 with npm, Homebrew with PostgreSQL 16 installed under `postgresql@16`, and Google Chrome in Applications. Ensure Python and Node are on PATH. Set `CHROME_PATH` only for a nonstandard Chrome location. Use a clean working copy for installation because npm ci replaces installed packages.

```sh
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/dev.txt
npm ci --legacy-peer-deps --no-audit
bash scripts/test-local.sh
```

[The runner](../scripts/test-local.sh) clears inherited settings, creates a temporary cluster with a private Unix socket, migrates it, checks Ruff, mypy and TypeScript, builds the frontend and runs pytest and three Playwright groups. It stops its cluster on exit and leaves diagnostic files in private temporary storage. The browser server uses loopback port 45892. No running demo is required.

Use this runner for the FastAPI application. The separate `scripts/check_demo.py` smoke check creates and archives fixtures and records a sale. Reserve it for a disposable demo.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Docker socket unavailable | Wait for Docker Desktop to finish starting and use its local context. |
| Port occupied | Stop the other local stack or choose a free port in the **new** copy before starting. Use that port in browser and health URLs. |
| Login fails or the store looks empty | Check the folder, project name, hostname and original settings. A new project has its own volume. |
| Old UI or missing camera access | Use a fresh browser profile on localhost and allow camera access. Typed barcode entry also works. |
| Payment response interrupted | Inspect Billing and pending payments first. Recover the original order or ask a manager to review it. Avoid charging again. |
| Missing PostgreSQL tools or browser errors | Check the Homebrew formula, Chrome location and availability of the test server port. |
