# PantryPal

**Inventory, expiry tracking and checkout for a small retail store.** PantryPal is a full-stack portfolio project built around a practical question. When a cashier sells the last available item, what should the next cashier, the stock manager and the sales report see?

The application connects product lookup, billing and inventory movements in PostgreSQL. It checks stock and expiry again at checkout and distinguishes a pending payment from a completed sale. The local demo uses fictional data and simulated online payments.

![Dashboard showing store stock and sales for a fictional retailer](docs/demo/dashboard-1440.png)

## Follow a sale

1. **Set up a store.** Sign into the seeded organization or start at **Subscribe**, simulate the onboarding payment and complete registration. Owners can invite staff and assign roles.
2. **Receive stock.** Add products with a price, cost, quantity and optional expiry date. Generate QR codes, look up barcodes and record stock adjustments separately from product edits.
3. **Check availability.** Review low stock and in-app expiry alerts. The sale cutoff follows Asia/Kolkata time. Held units reduce available stock while a payment is pending.
4. **Bill a customer.** Select a saved customer or choose Guest Customer and enter an Indian mobile number. Quick POS supports camera and typed product codes. For the simulated Razorpay flow, use Barcode Scanner → Checkout. Find completed bills and PDF invoices in Billing.
5. **Check the outcome.** Compare the remaining quantity with the sale and review revenue, order count, products and payment mix in Reports & Analytics.

## Screenshots

These screenshots show fictional records from earlier demo sessions. The current checkout also validates a guest mobile number. Totals will vary with local activity.

| Screen | What to look for |
| --- | --- |
| [Dashboard](docs/demo/dashboard-1440.png) | Sales trend, low stock and expiring batches |
| [Inventory on mobile](docs/demo/inventory-390.png) | Search, sort and add-product controls |
| [Quick POS](docs/demo/phase1/pos.png) | Cart, discount, tax and tender |
| [Expiry warning at checkout](docs/demo/phase1/expiry.png) | Same-day sale cutoff |
| [Reports & Analytics](docs/demo/analytics-1440.png) | Period sales alongside current inventory |

## Run locally on macOS

Install Docker Desktop with Compose v2 and Python 3. Start Docker Desktop, open the project folder in VS Code and run these commands in its terminal. The first build needs internet access for images and dependencies.

**For a fresh portfolio copy**, use the project name below throughout. It keeps the database separate from a previous default installation. Choose a new Compose project name if this one already has a database. Run only one stack on the default port.

```sh
test -f .env || python3 scripts/demo_env.py
docker compose -p pantrypal-portfolio up --build -d --wait
curl -fsS http://localhost:8787/health/ready
```

The generator reads [.env.example](.env.example) and fills blank fields with random local values. Keep the resulting file private. The app initializes a fresh database, applies migrations and seeds **Fresh Basket Market** with Lake Road Store, 12 products and three customers.

Open [PantryPal](http://localhost:8787). Sign in as the fictional user **demo** using the password from the `DEMO_PASSWORD` field in your local file. Keep that file off screen. For a quick test, type **PP0001** into Barcode Scanner, press Enter, confirm the rice, open the cart, select a seeded customer and complete a simulated Razorpay purchase. Check Billing and Inventory. See the [three-minute walkthrough](docs/portfolio-demo.md) for a repeatable presentation.

Stop when finished. Run the second command when you want to resume with the same database.

```sh
docker compose -p pantrypal-portfolio stop
docker compose -p pantrypal-portfolio up -d --wait
```

### Environment and migrations

Leave the four credential fields in the template blank. The generator creates independent values for `DEMO_DB_PASSWORD`, `DEMO_ACCESS_SECRET`, `DEMO_REFRESH_SECRET` and `DEMO_PASSWORD`. Set `DEMO_PORT` and `STORE_EXPIRY_CUTOFF` in the private file before startup if needed. The separate [FastAPI template](env-examples/fastapi.env.example) lists process variables for running the API outside Compose.

Compose runs `python -m backend.demo` on startup. It bootstraps an empty local schema, runs Alembic and seeds the demo. For a local update, rebuild with the same project name and original settings after backing up the database. Verify revision `0004 (head)` with this command.

```sh
docker compose -p pantrypal-portfolio exec -T app alembic current
```

For a prepared development schema, use `alembic upgrade head` with the intended local database selected. Revision 0001 validates the baseline schema. See [initial setup](docs/development.md#check-health-logs-and-migrations) for empty test databases and [deployment instructions](docs/deployment.md) for release checks.

### Camera QR scanning and guest billing

Allow camera access on localhost and hold a product QR code in view. The scanner uses the browser camera and ZXing. You can also type the product code. For a guest sale, enter a fictional ten-digit Indian mobile number beginning with 6–9. The API accepts an optional +91 prefix and stores the number on the bill without creating a customer.

## How the pieces fit

```mermaid
flowchart LR
    Browser -->|page and assets| Nginx
    Nginx -->|Vite build| React["React + TypeScript in browser"]
    React -->|same-origin /api| Nginx
    Nginx --> FastAPI["Python / FastAPI"]
    FastAPI --> ORM["SQLAlchemy + psycopg"]
    ORM --> PG[(PostgreSQL 16)]
    Alembic -->|schema revisions| PG
```

Docker Compose runs Nginx, the API and PostgreSQL. Only Nginx binds to the Mac's loopback interface. The React client uses TypeScript and Tailwind CSS. React Router handles navigation, TanStack Query reads server data and Recharts draws reports. FastAPI routes call Python services backed by SQLAlchemy models. Alembic manages schema revisions during local startup.

### Authentication, role-based access control (RBAC) and organization isolation

The browser uses an HttpOnly session cookie. The API checks the active session, organization and role. Owners have organization-wide access, store managers review their store's sales, inventory managers have stock reporting and cashiers see their own sales. Product and customer data are shared within an organization. See [architecture and checkout](docs/architecture.md) for transaction boundaries and retry behavior.

## Tests

On a Mac with Python 3.13, Node.js 22, Homebrew PostgreSQL 16 and Google Chrome, run the following from a fresh project folder.

```sh
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/dev.txt
npm ci --legacy-peer-deps --no-audit
bash scripts/test-local.sh
```

The script uses a temporary PostgreSQL cluster, runs Ruff, mypy, TypeScript and the frontend build, then exercises pytest and Playwright. See the [developer guide](docs/development.md) for logs, migrations and troubleshooting.

## Project map

| Path | Responsibility |
| --- | --- |
| `client/src/`, `shared/` | React pages, components, browser state and shared TypeScript definitions |
| `backend/main.py`, `backend/routes/` | FastAPI application, middleware and HTTP routes |
| `backend/services/` | Pricing, inventory, expiry, reservations, providers and analytics |
| `backend/models.py`, `backend/migrations/` | Data model and Alembic revisions |
| `backend/tests/`, `tests/` | Python, API and browser tests |
| `Dockerfile`, `docker-compose.yml`, `nginx/` | Local images, service startup and reverse proxy |
| `scripts/`, `docs/` | Setup, verification, design notes and demo guide |

## Scope and security

Use fictional data on localhost. Keep settings, invitation links and browser storage private. The demo disables email and SMS delivery. No live provider account is required. Quick POS records the selected tender. A card or UPI entry does not move money.

Offline queues require server validation on reconnect. Expiry alerts are in-app and use one cutoff across stores. Analytics shows gross finalized sales before credit notes and current inventory. Older invoices may lack historical product or store details. Exceptional captures require manual review.

Future work could include hardware scanner testing, wider offline recovery coverage and isolated provider sandbox validation. Hosting, backup recovery and HTTPS configuration need a separate review before any public deployment.

## Project background

**Vansh · Portfolio and learning project.** I built PantryPal and migrated the Express backend to FastAPI with AI-assisted development. The migration kept the React client and focused on API compatibility, role boundaries and checkout correctness.
