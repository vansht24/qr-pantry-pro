# PantryPal

**Inventory, expiry tracking and point of sale for small retailers**

A cashier starts a payment for the last carton of milk. Before the payment finishes, a second cashier scans the same carton. Can the store sell it twice?

PantryPal keeps three facts separate. **On hand** tells the stock manager what is physically present. **Available** subtracts units held for pending payments. A unit counts as **sold** once the bill is finalized. The distinction matters when payment stalls, a till reconnects or the product reaches its expiry cutoff mid-checkout.

[Run locally](#run-locally) · [Try a sale](#demo-walkthrough) · [Explore the architecture](#system-architecture) · [Run the tests](#testing)

![PantryPal dashboard with sales trend, product categories, low stock and expiring batches](docs/demo/dashboard-1440.png)

> **Portfolio demo** · The local stack uses fictional records and mock Razorpay payments. Cash, card and UPI are recorded tender choices. No money moves. Email and SMS invitations are disabled.

## Contents

- [Retail workflow](#retail-workflow) · [Screenshots](#screenshots)
- [Local setup](#run-locally) · [Configuration](#environment-configuration) · [Demo walkthrough](#demo-walkthrough) · [Troubleshooting](#troubleshooting)
- [System architecture](#system-architecture) · [API guide](#api-guide) · [Data model](#data-model) · [Migrations](#database-initialization-and-migrations)
- [Inventory and expiry](#inventory-and-expiry) · [Checkout and payment recovery](#checkout-and-payment-recovery) · [Reports](#reports-and-analytics)
- [Access and security](#access-and-security) · [Testing](#testing) · [Repository map](#repository-map)
- [Limitations and roadmap](#limitations-and-roadmap) · [Project background](#project-background)

## Retail workflow

| Stage | What the retailer does | What PantryPal records or checks |
| --- | --- | --- |
| Set up | Use the seeded store or start at **Subscribe** and complete simulated onboarding | Organization, store, owner membership and invitations for staff |
| Receive stock | Add a product with MRP, cost, opening quantity and optional expiry | Product record and an opening movement for positive stock |
| Monitor | Review low stock and Expiry Alerts, then correct a physical count | Stock movements, pending holds and the sale cutoff |
| Sell | Search or scan, select a customer or guest, apply discount and tax | Priced bill lines and either a finalized sale or a payment reservation |
| Review | Open Billing, view the invoice or generate a PDF | Bill details, saved product names and recorded tender |
| Reconcile | Refresh Reports & Analytics and investigate uncertain payments | Finalized sales, current stock and unresolved payment records |

### Screenshots

These captures come from earlier demo sessions. The POS images predate required customer selection or guest mobile entry. The expiry image shows a **same-day warning** while the item is still sellable. Expand each view for the original screenshot.

<details>
<summary>Inventory on mobile · Find a product by name, category or sort order</summary>

<img src="docs/demo/inventory-390.png" width="300" alt="Mobile inventory search, filters and add-product control">

</details>

<details>
<summary>Quick POS · Inspect a cart with a discount, tax and card tender</summary>

<img src="docs/demo/phase1/pos.png" width="900" alt="Quick POS with one coffee, a 10 percent discount and 5 percent tax">

</details>

<details>
<summary>Expiry validation · Read the sale cutoff beside the cart item</summary>

<img src="docs/demo/phase1/expiry.png" width="900" alt="Coffee marked as expiring today with a sell-before time in IST">

</details>

<details>
<summary>Reports &amp; Analytics · Compare sales, payment mix and current inventory</summary>

<img src="docs/demo/analytics-1440.png" width="760" alt="Sales over time, payment methods, customers, inventory movements and expiry buckets">

</details>

## Run locally

The documented setup uses macOS, Git, Python 3, curl and Docker Desktop with Docker Compose v2 or later supporting `--wait`. Start Docker Desktop first. The initial build downloads images and dependencies. Docker supplies Node.js, the API runtime and PostgreSQL.

### 1. Get the portfolio branch

```sh
git clone --branch pantrypal-clean --single-branch https://github.com/vansht24/qr-pantry-pro.git
cd qr-pantry-pro
```

Already on `pantrypal-clean`? Start at step 2 in the repository root.

### 2. Prepare the environment and start the stack

Use **`-p pantrypal-portfolio` throughout**. The [Compose file](docker-compose.yml) defaults to `pantrypal-local`. The project name selects the database volume, so copying the folder alone does not create an independent installation. For an existing stack, keep its original project name, Docker context and private settings together.

```sh
test -f .env || python3 scripts/demo_env.py
docker compose -p pantrypal-portfolio config --quiet
docker compose -p pantrypal-portfolio up --build -d --wait
docker compose -p pantrypal-portfolio ps
```

Expect `db` and `app` to be healthy and `nginx` to be running. Use a terminal without exported demo settings that override the file.

### 3. Check the application and schema

```sh
curl -fsS http://localhost:8787/health/live
curl -fsS http://localhost:8787/health/ready
docker compose -p pantrypal-portfolio exec -T app alembic current
```

Both probes should return `{"status":"ok"}`. Liveness checks the API process. Readiness also runs `SELECT 1` against PostgreSQL. Check the schema separately for `0004 (head)`.

### Environment configuration

The [generator](scripts/demo_env.py) reads [.env.example](.env.example) and creates a private `.env` with exclusive creation and mode `0600`. Leave the template's generated fields blank. An empty copy of the template will fail Compose validation.

| Setting | Purpose |
| --- | --- |
| `DEMO_DB_PASSWORD` | Generated PostgreSQL password used to construct the internal database URL |
| `DEMO_ACCESS_SECRET`, `DEMO_REFRESH_SECRET` | Independently generated signing keys for the API |
| `DEMO_PASSWORD` | Initial password for the seeded account |
| `DEMO_PORT` | Loopback web port, default `8787`. Use the selected port in every local URL. |
| `STORE_EXPIRY_CUTOFF` | Exclusive local sale cutoff, default `24:00` in Asia/Kolkata |

Compose sets development mode, the browser origins, `PAYMENT_MODE=mock` and disabled invite delivery. See the [FastAPI environment template](env-examples/fastapi.env.example) for standalone process settings. Keep generated values private. Changing a password in the file does not update an existing database account or seeded user.

### Demo walkthrough

Open [PantryPal on localhost](http://localhost:8787). Sign in as **demo** using the initial password from `DEMO_PASSWORD` in your private file. A fresh installation seeds **Fresh Basket Market**, **Lake Road Store**, 12 products and three customers.

**Trace a single sale.** Use an online session with no other cashier making sales. This exercise saves a product and a bill.

1. In **Reports & Analytics**, select **Today** and note revenue and the completed bill count.
2. In **Inventory → Add Product**, create *Portfolio Tea* under Beverages. Set MRP to ₹100, cost to ₹60, stock to 8 and expiry to five days ahead. Find it in **Expiry Alerts**.
3. In **Quick POS**, add one tea, select a seeded customer and choose cash, zero discount and 5% tax. Confirm ₹105 and press **Checkout** once.
4. Choose **View Bills → View** and inspect the invoice. Check the following changes before making another sale.

| View | Expected result |
| --- | --- |
| Billing | One new bill with ₹100 merchandise and ₹5 tax |
| Inventory | Seven units of tea remaining |
| Reports & Analytics → Today | One additional completed bill and ₹105 more revenue after refresh |

**Try a separate mock payment.** In **Barcode Scanner**, enter `PP0001` and press Enter. Confirm Basmati Rice is available, then choose **Confirm & Add → View Cart**, select a customer and choose **Razorpay → Complete Purchase**. Check the confirmation and bill. See the [timed presentation guide](docs/portfolio-demo.md) for a longer walkthrough.

### Stop and resume

Stop the services while retaining the named volume. Run the second command when ready to resume.

```sh
docker compose -p pantrypal-portfolio stop
docker compose -p pantrypal-portfolio up -d --wait
```

Reopen the original bill to check persistence. After source changes, use the build command in step 2 with the same settings. Back up any data you need before schema changes.

### Troubleshooting

| Symptom | First check |
| --- | --- |
| Docker unavailable or port occupied | Wait for Docker Desktop, check the selected context and free the port or change `DEMO_PORT` in the new installation. |
| Login fails or records appear missing | Verify the project name, original settings and browser hostname. Keep the existing volume intact. |
| Readiness fails or revision is behind | Inspect `docker compose -p pantrypal-portfolio logs --tail=30 app` locally. Check database startup and rebuild the current branch. Redact logs before sharing. |
| Camera unavailable or stale UI | Try a fresh localhost browser profile, allow camera access or enter the code manually. |
| Checkout response lost or **Bill Queued** appears | Reconnect with the same account, check Billing and pending payments, then recover the original checkout before starting another one. |

## System architecture

PantryPal runs a React application and one FastAPI service backed by PostgreSQL. Billing, inventory and payment recovery share a database, so a direct sale can update the bill and stock within one SQLAlchemy transaction.

```mermaid
flowchart LR
    UI["React in the browser"] -->|HTTP on loopback| Web["Nginx"]
    Web -->|Vite assets| UI
    Web -->|API and health requests| API["FastAPI on Uvicorn"]
    API --> Routes["Routes and identity checks"]
    Routes --> Services["Retail services"]
    API --> Sweep["Reservation recovery"]
    Sweep --> Services
    Services --> ORM["SQLAlchemy and psycopg"]
    ORM --> DB[(PostgreSQL 16)]
    Init["Demo bootstrap and Alembic"] --> DB
```

### Technology stack

| Layer | Tools | Responsibility |
| --- | --- | --- |
| Interface | React, TypeScript, Tailwind CSS, React Router | Responsive inventory, cashier and reporting screens |
| Browser data | TanStack Query, Zustand, IndexedDB | Server reads, cart and registration state, queued bills |
| Scanning and reports | ZXing, Python qrcode, Recharts | Camera decoding, product QR generation and sales charts |
| API | Python 3.13, FastAPI, Pydantic, Uvicorn | HTTP contracts, validation and request dependencies |
| Persistence | PostgreSQL 16, SQLAlchemy, psycopg, Alembic | Relational records, row locks, transactions and versioned schema changes |
| Delivery | Vite, Docker Compose, Nginx | Build the client and serve the application from one local origin |

### Frontend and scanning

[App.tsx](client/src/App.tsx) mounts the query client, authentication provider and protected routes. [AuthContext](client/src/contexts/AuthContext.tsx) restores the browser identity through `/api/auth/me`. The [refresh hook](client/src/hooks/useRefresh.ts) coordinates store refreshes and query caches. Zustand keeps [cart state](client/src/stores/cartStore.ts) across navigation and excludes passwords from the [saved registration draft](client/src/stores/registrationStore.ts).

[CameraScanner](client/src/components/CameraScanner.tsx) requests a media stream with `getUserMedia`, decodes frames with ZXing and stops camera tracks on cleanup. The [Barcode Scanner page](client/src/pages/BarcodeScannerPhysical.tsx) also accepts keyboard input ending in Enter. A typed code works without camera permission.

The [product API](backend/routes/products.py) generates a QR PNG containing the product UUID. Lookup accepts a barcode, QR value, UUID or JSON containing `id` or `qr_code`. It searches active products in the current organization. The scanned value identifies the item. The server reads the price from the catalog when it creates the bill line.

### Backend and operations

- [main.py](backend/main.py) registers six routers covering authentication, staff, products, bills, subscriptions and reports. It also starts reservation recovery outside tests.
- [Pydantic schemas](backend/schemas.py) constrain UUIDs, quantities, money, percentages and customer input. Routes resolve the actor and coordinate operations. [Services](backend/services/) implement stock changes, pricing, expiry, reservations, provider calls and reporting.
- The [database dependency](backend/db.py) opens a SQLAlchemy session and transaction with UTC as the local database time zone. Normal completion commits. Exceptions escaping the transaction roll it back.
- Validation failures return `400` with field locations. Integrity conflicts return `409`, database availability errors return `503` and unexpected failures receive a generic `500`. Request logs include a request ID, method, duration and status. [Monitoring](backend/monitoring.py) includes Prometheus counters and timing plus optional Sentry reporting.

### Docker and routing

The [Dockerfile](Dockerfile) builds the client under Node.js 22 and copies the Vite output into the `web` and `api` targets. The API runs as a non-root user. Compose waits for PostgreSQL, initializes the database, starts Uvicorn on internal port 5000 and waits for readiness before starting Nginx.

Only Nginx publishes a host port, bound to `127.0.0.1`. Its [configuration](nginx/nginx.conf) serves static assets, falls back to `index.html` for client routes and proxies `/api` and `/health/`. FastAPI's development `/docs` and `/metrics` endpoints are outside those proxy paths. PostgreSQL persists in the project's `demo-postgres` volume.

### Engineering trade-offs

| Decision | Benefit | Cost |
| --- | --- | --- |
| Lock product rows in a stable order | Competing checkouts coordinate through PostgreSQL, with fewer opportunities for conflicting lock orders. | A busy product can make another till wait. |
| Keep recovery in the API process | The demo needs no separate worker service. | Automatic checks pause while the API is down. An uncertain payment can keep units unavailable. |
| Save invoice details at sale time | A later catalog rename leaves the saved line description intact. | Historical rows without snapshots still need fallbacks. |

## API guide

Selected routes below use the **`/api` prefix**. Braces denote path parameters. Follow the linked router for request bodies and role checks.

| Router | Method and path | Use |
| --- | --- | --- |
| [Auth](backend/routes/auth.py) | `POST /auth/login` · `GET /auth/me` · `POST /auth/refresh` · `POST /auth/logout` | Start, inspect, rotate or revoke a session |
| [Staff](backend/routes/staff.py) | `POST /org/invite` · `POST /invite/accept` | Invite staff and accept a single-use invitation |
| [Products](backend/routes/products.py) | `GET /products` · `POST /products` · `GET /products/search/{code}` | Browse, receive or identify products |
| Products | `PATCH /products/{id}/stock` · `GET /inventory-transactions` | Adjust a count and inspect movement history |
| [Bills](backend/routes/bills.py) | `POST /bills` · `GET /bills/{bid}` | Submit a cart or read an invoice |
| Bills | `POST /bills/{bid}/items` · `PATCH /bills/{bid}/finalize` | Build and complete a non-Razorpay draft |
| Bills | `POST /bills/{bid}/order` · `POST /bills/{bid}/payment` | Start an order and submit payment details |
| Bills | `GET /bills/{bid}/payments` · `POST /bills/{bid}/refresh` | Inspect payment state or recheck a reservation |
| Bills | `GET /payments/reconciliation` · `POST /payments/reconciliation/{bid}` | List held and exceptional payments or record a manager's resolution |
| [Reports](backend/routes/reports.py) | `GET /dashboard/stats` · `GET /analytics` · `GET /reports/inventory` | Read dashboard, sales and inventory summaries |
| [Subscriptions](backend/routes/subscriptions.py) | `GET /plans` · `GET /subscription/status` | Read plan options and subscription status |

## Data model

The diagram shows selected foreign keys from the [SQLAlchemy models](backend/models.py). A bill can exist before it has lines. A guest bill has no customer link. A reservation uses the bill ID as its primary key, allowing at most one reservation per bill.

```mermaid
erDiagram
    organizations ||..o{ stores : contains
    organizations ||..o{ user_roles : scopes
    users ||..o{ user_roles : receives
    roles ||..o{ user_roles : defines
    stores |o..o{ user_roles : limits
    users ||..o{ sessions : opens
    organizations ||..o{ products : owns
    organizations ||..o{ customers : serves
    organizations ||..o{ bills : issues
    organizations ||..o{ offline_queue : scopes
    customers |o..o{ bills : identifies
    bills ||..o{ bill_items : contains
    products ||..o{ bill_items : appears_on
    products ||..o{ inventory_transactions : has
    bills ||--o| checkout_reservations : has
    bills ||..o{ credit_notes : receives
```

- **Organization and store.** Membership joins a user, organization and role with an optional store. Products and customers are shared across the organization. Store assignment narrows sales visibility while stock remains pooled.
- **Invoice history.** New bills retain organization and store names, and lines retain product names and unit prices. Older rows can lack these snapshots. The API can fall back to the current product name.
- **Application references.** The service writes the bill ID into a sale movement's text `reference_id` and reuses it as the synchronized `offline_queue.id`. Neither column declares a foreign key to `bills`. The bill's `store_id` and `created_by` are also attribution fields.
- **Saved carts and holds.** `held_bills` lets a cashier park a cart. Only bill lines linked to a `held` checkout reservation contribute to reserved stock.

### Database initialization and migrations

Compose runs [backend.demo](backend/demo.py) before Uvicorn. On a blank local database, [bootstrap](backend/bootstrap.py) creates the model tables and four default roles. The demo then runs Alembic to head and skips sample data creation if the demo user already exists.

| [Revision](backend/migrations/versions/) | Change |
| --- | --- |
| `0001` | Validate the inherited schema against the baseline. An empty database needs bootstrap first. |
| `0002` | Add or check the checkout reservation table. |
| `0003` | Add nullable invoice snapshots, creator and store attribution, movement deltas and credit approval fields. |
| `0004` | Add nullable `bills.guest_phone` while preserving historical bills. |

Inspect the migration chain on the running stack.

```sh
docker compose -p pantrypal-portfolio exec -T app alembic history
docker compose -p pantrypal-portfolio exec -T app alembic current
```

The isolated test runner invokes `python -m backend.bootstrap` followed by `alembic upgrade head` on its own empty database. Let Compose or the runner select the database. Revisions `0003` and `0004` retain added columns on downgrade, so recovery planning requires a backup. See [local database operations](docs/development.md#check-health-logs-and-migrations).

## Inventory and expiry

### Counting available stock

The [inventory service](backend/services/inventory.py) calculates available units as on-hand quantity minus the sum of held bill-line quantities. Consider two tills competing for the last carton.

| Event | On hand | Held | Available | Completed sales |
| --- | ---: | ---: | ---: | ---: |
| Start | 1 | 0 | 1 | 0 |
| Till A reserves the carton | 1 | 1 | 0 | 0 |
| Till B attempts a cash sale and the stock check rejects it | 1 | 1 | 0 | 0 |
| Till A completes payment and fulfillment | 0 | 0 | 0 | 1 |

If the unpaid hold is released instead, availability returns to one without a stock movement.

Catalog edits leave the count alone. The stock endpoint locks the organization's product row for `add`, `subtract` or `set`. A physical recount supplies `expected_quantity` with `set` so a sale made after the count can invalidate it. The service rejects zero deltas, negative balances and reductions below reserved stock. Each adjustment records the signed change, actor and reference.

### Expiry at the point of sale

[Browser warnings](client/src/lib/expiry.ts) help the cashier decide what to scan. The [API cutoff](backend/services/expiry.py) uses **Asia/Kolkata** and applies to products with an expiry date. With the default `24:00`, a product remains eligible throughout its expiry date. With `18:00`, the API rejects it from 18:00 that day with HTTP `409` and `X-Pantry-Error: product-expired`.

The service checks expiry when adding a line, when reserving stock and during fulfillment. It checks again using the finalization timestamp. A cart opened before the cutoff can therefore fail at checkout.

## Checkout and payment recovery

### From cart to invoice

1. **Identify the buyer.** Select a saved customer, supply a new customer or choose **Guest Customer**. A guest mobile must contain ten digits beginning with 6–9, optionally prefixed by `+91`. The API normalizes it to `+91` plus ten digits and saves it only on the bill. Use fictional data.
2. **Price the lines.** [Billing](backend/services/billing.py) multiplies catalog MRP by quantity, applies the line discount and rounds to two decimal places using decimal half-up rounding. For percentage-based bill adjustments, the route applies the bill discount before calculating tax. It rejects a simultaneous nonzero amount and percentage for the same adjustment.
3. **Choose the path.** A complete cash, card or UPI cart goes directly to finalization. Razorpay requires the full cart and a stable `local_id`. It creates a pending bill and a reservation.
4. **Finalize.** The service locks products in product-ID order, validates expiry and deducts each line through the inventory service. It records sale movements, the completion time and the actor. A failed direct checkout rolls back the transaction, including any earlier deductions in that request.

### Reservation lifecycle

The [reservation service](backend/services/reservations.py) aggregates repeated lines by product and checks availability under row locks. A positive payment amount is required. The table distinguishes database state from the status returned by `GET /api/bills/{bid}/payments`.

| Reservation | Payment status | Effect |
| --- | --- | --- |
| `held` | `pending_payment` | Units are unavailable to other sales. Physical stock stays unchanged. |
| `completed` | `finalized` | Payment verification and fulfillment succeeded. Inventory and sales reflect the purchase. |
| `released` | `released` | The expired hold no longer consumes availability. |
| `reconciliation` | `reconciliation` | Capture was recorded but fulfillment hit a handled conflict. The bill remains unfinished. |
| `resolved` | `resolved` | A manager recorded a resolution note, identity and time. This does not issue a refund or finalize the sale. |

**The 15-minute deadline triggers a check.** Closing a tab leaves the hold intact. Outside tests, FastAPI runs a recovery sweep with a 30-second pause between passes. An expired mock hold or a hold without an external order can be released on refresh. For an external order, an inconclusive provider response leaves stock held for another check.

**Capture and fulfillment can diverge.** The demo uses a bill-specific mock reference within the active hold. The separate provider path checks the payment ID, order, capture status, amount and INR currency. After recording capture, the service attempts fulfillment inside a SQLAlchemy savepoint. A handled `400`, `404` or `409` rolls back fulfillment changes while preserving the capture for review. This is a local database boundary. External settlement and refunds require separate handling.

### Retries and offline sales

[Quick POS](client/src/pages/QuickPOS.tsx) can save bills in an [IndexedDB queue](client/src/lib/offlineQueue.ts). Queuing does not reserve units. On reconnect the API checks the submitted queue owner against the authenticated organization and user. Stock and expiry can change while the till is offline.

For a submitted `local_id`, the [bill route](backend/routes/bills.py) takes a PostgreSQL transaction advisory lock keyed by organization and local ID. It compares a fingerprint of the validated request with the synchronized record. A matching retry returns the existing authorized bill. A conflicting payload returns `409`. This protection depends on reusing the original ID and payload. A new ID represents another checkout.

## Reports and analytics

[Reports & Analytics](client/src/pages/Reports.tsx) reads the [analytics service](backend/services/analytics.py) through `GET /api/analytics`. Rolling, current-month, previous-month and custom periods use local calendar boundaries converted to UTC. Custom ranges can span up to 366 days.

- **Sales** use the finalization timestamp. A bill with a reservation qualifies only when that reservation is completed. Revenue sums final amounts including tax, before credit notes. Daily and payment-method totals use bill amounts. Product rankings use line data, so bill-level discounts and tax can cause the totals to differ.
- **Credit notes** require manager access and a finalized bill. New credits cannot exceed the remaining uncredited amount. Recording a credit does not automatically return stock or send funds.
- **Inventory** combines period movements with current quantities and expiry buckets. Selecting last month does not reconstruct stock at last month's close.

## Access and security

[Authentication](backend/security.py) uses bcrypt password hashes and signed JWTs. Browser login sets a seven-day HttpOnly, SameSite=Lax refresh cookie. The session row stores a digest of the refresh token. The API also supports 15-minute bearer access tokens. Protected requests verify the session and active user, then resolve organization membership, role and store. Refresh locks and revokes the previous session before issuing a replacement. Logout revokes the session.

| Role | Examples of server-enforced scope |
| --- | --- |
| Owner / admin | Organization-wide sales, inventory, reports and staff management |
| Store manager | Assigned-store sales and reconciliation, permitted staff roles and organization inventory |
| Inventory manager | Product and stock changes, expiry review and inventory reports. Financial analytics require a manager role. |
| Cashier | Checkout, limited customer selection and bills created by that cashier |

Organization filters and role checks run in the API. [Sales queries](backend/services/billing.py) add store or creator restrictions to the organization predicate. Staff invitations expire and can be accepted once.

The API checks browser origins, limits write request size, applies process-local throttling to selected endpoints and marks API responses `no-store`. Keep invitation links, guest numbers, downloaded invoices and browser storage private. The local stack uses HTTP on loopback. A hosted installation would need HTTPS, managed secrets, database transport protection, tested restores and a review of rate limiting across processes. See the [deployment checklist](docs/deployment.md).

## Testing

The [macOS test runner](scripts/test-local.sh) uses a disposable PostgreSQL cluster. It runs independently of the portfolio stack. Install Python 3.13, Node.js 22 with npm, Homebrew PostgreSQL 16 (`postgresql@16`), OpenSSL and Google Chrome in Applications. Set `CHROME_PATH` for a different browser location. Keep loopback port `45892` free.

From a fresh working copy at the repository root, run the following. `npm ci` replaces installed packages.

```sh
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/dev.txt
npm ci --legacy-peer-deps --no-audit
bash scripts/test-local.sh
```

The runner clears inherited settings, starts PostgreSQL on a private Unix socket, creates `pantrypal_test`, bootstraps the schema and runs migrations. It stops the cluster on exit and leaves diagnostics in private temporary storage.

| Layer | Checks in the repository |
| --- | --- |
| Static checks and build | [Ruff and mypy](pyproject.toml), [TypeScript and Vite](package.json) |
| [Pytest API and database tests](backend/tests/) | Organization boundaries, concurrent sales, rounding, guest billing, migration compatibility, expiry changes and reporting dates |
| [Reservation tests](backend/tests/test_reservations.py) | Simultaneous checkouts, restart recovery, missing callbacks and retry identifiers |
| [Python browser test](backend/tests/test_browser.py) | Browser workflows and queued bills with browser testing enabled by the runner |
| [Playwright integration tests](tests/integration/) | Checkout API contracts, payment validation, duplicate settlement and timing checks |
| [Playwright end-to-end tests](tests/e2e/) | Login, scanner input, camera permission handling, cart persistence, checkout and responsive reports |

[Playwright](playwright.config.ts) starts the local Python browser server. The runner separates integration, regular browser and `@integrity` cases into fresh server processes to avoid sharing one authentication quota. Use the runner for the isolated environment. The separate [demo smoke script](scripts/check_demo.py) creates fixtures and records a sale, so reserve it for a disposable demo.

## Repository map

| Path | Where to start |
| --- | --- |
| [client/src/](client/src/) | Routed pages, components, contexts, hooks, browser libraries and state stores |
| [shared/](shared/) | TypeScript schema and registration definitions |
| [backend/routes/](backend/routes/) · [backend/services/](backend/services/) | HTTP entry points and business rules |
| [backend/models.py](backend/models.py) · [backend/migrations/](backend/migrations/) | ORM mappings and schema history |
| [backend/requirements.txt](backend/requirements.txt) · [backend/dev.txt](backend/dev.txt) | Runtime and development dependencies |
| [backend/tests/](backend/tests/) · [tests/](tests/) | Python fixtures, API checks and browser scenarios |
| [scripts/](scripts/) · [nginx/](nginx/) | Demo setup, local verification and reverse proxy configuration |
| [docs/](docs/) | [Architecture notes](docs/architecture.md), [developer guide](docs/development.md), deployment guidance and demo assets |

## Limitations and roadmap

| Current boundary | Proposed next step |
| --- | --- |
| Shared organization stock and one expiry cutoff across stores | Model store-level balances and per-store sale policies. |
| Offline submissions can conflict with newer sales | Expand recovery tests across interrupted syncs and account changes. |
| Camera and keyboard flows have browser coverage | Validate physical scanners and cameras across representative devices. |
| Local payments are simulated, exceptional captures require review and receipt delivery returns `501` | Exercise provider sandboxes separately and define refund and delivery procedures. |
| Local Compose setup with seeded data | Rehearse deployment and restore procedures in an isolated staging environment. |

## Project background

I built PantryPal as a portfolio and learning project to explore how decisions at a retail counter affect inventory and reporting. I used AI assistance during development and migrated the Express backend to FastAPI while retaining the React and TypeScript client and the PostgreSQL data model.

One migration challenge was keeping existing screens compatible with a different server runtime. The [row serializer](backend/db.py) formats decimal values as fixed-point strings and UTC timestamps with milliseconds. The [integration tests](backend/tests/test_integrations.py) compare selected response statuses and top-level keys against [captured Express contracts](backend/tests/express_contracts.json). Those checks cover the migration boundary. The checkout and browser tests exercise what happens to a sale across requests.

— Vansh
