# Deploy the local portfolio demo

The supplied stack runs on loopback with mock payments, disabled message delivery and fictional records. Use [the setup guide](development.md) for prerequisites and environment settings. Run from the repository root with a new Compose project name for each independent installation.

```sh
test -f .env || python3 scripts/demo_env.py
docker compose -p pantrypal-portfolio config --quiet
docker compose -p pantrypal-portfolio up --build -d --wait
docker compose -p pantrypal-portfolio ps
docker compose -p pantrypal-portfolio exec -T app alembic current
curl -fsS http://localhost:8787/health/ready
```

Expect three healthy services or running services where no health check is configured, revision 0004 and a successful readiness response. Sign in and follow the [sale walkthrough](portfolio-demo.md). Check the invoice and stock change. Stop with `docker compose -p pantrypal-portfolio stop`. Retain the private environment file and database volume for restarts.

## Before any hosted deployment

The local Compose file seeds demo accounts. Keep it private. A hosted release needs separate infrastructure and validation.

- Build the Dockerfile targets `web` and `api` from the same reviewed revision. Scan dependencies and images. Terminate HTTPS at the ingress, route Nginx to the private API and allow only the intended browser origins.
- Supply independent signing keys and database credentials through a secret manager. Require verified PostgreSQL TLS, restrict database access and test backup restoration.
- Prepare and validate the baseline schema and roles before running Alembic. The local bootstrap and demo commands are restricted to development and tests. Rehearse upgrades on a staging copy, run migrations once before serving traffic and check readiness. Some downgrades retain columns, so plan recovery from a tested backup.
- Review payment and messaging integrations separately. Verify cookie behavior, role and organization boundaries, retention of guest phone numbers, browser storage and redaction of invite URLs in logs. Test camera permission on the final HTTPS origin.
