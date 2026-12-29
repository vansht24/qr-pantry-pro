# PantryPal architecture

[Overview](../README.md) · [Local operations](development.md) · [Demo](portfolio-demo.md)

PantryPal runs one Python application with a relational database. A sale, the associated stock movements and the state reported to a manager all use the same PostgreSQL records.

## Request path

```mermaid
flowchart LR
  B[Browser] --> R[React frontend]
  R -->|JSON and cookie| N[Nginx reverse proxy]
  N -->|static files| R
  N -->|/api and /health| F[FastAPI backend]
  F --> S[SQLAlchemy]
  S --> P[(PostgreSQL)]
  subgraph Modules inside FastAPI
    A[Authentication and roles]
    I[Inventory]
    C[Billing and reservations]
    E[Expiry checks]
    T[Analytics]
    C --> I
    C --> E
  end
  F -.-> A
  F -.-> I
  F -.-> C
  F -.-> T
```

The dotted lines group Python responsibilities. The modules run in the API process. Docker builds the React bundle with Vite. The `nginx` service serves it and forwards requests to `app` on port 5000. The `db` service stores PostgreSQL 16 data in the Compose project's `demo-postgres` volume. Only the web port is published, on loopback.

## Browser and API

React Router selects the screen. TanStack Query handles API reads and refetches. Zustand holds client state such as registration progress. Registration excludes password fields from persistence. Quick POS can queue sales in IndexedDB with organization and user ownership. A queued sale still needs server acceptance when connectivity returns.

[FastAPI](../backend/main.py) mounts routes under `/api`. Request schemas check input structure. Route handlers resolve identity and apply role checks before calling services. [Database dependencies](../backend/db.py) open a SQLAlchemy session and transaction with UTC timestamps. A successful transaction commits and an unhandled exception rolls it back. The API retains compatibility conventions such as decimal strings for PostgreSQL numeric values.

## Identity and access

1. `POST /api/auth/login` checks a bcrypt password hash. New hashes use cost 12.
2. [Session creation](../backend/security.py) stores a digest of the refresh token and sends a signed, seven-day HttpOnly cookie with SameSite=Lax. The API also supports short-lived bearer access tokens. Normal browser navigation uses cookies.
3. `GET /api/auth/me` restores identity. Protected requests check token validity, the active session, user and organization membership. The server resolves role and store before scoping data.
4. `POST /api/auth/refresh` locks the session during rotation. Reusing the old cookie fails. Logout revokes the session. Staff set their own passwords using time-limited, single-use invitations.

| Role | Example boundary |
| --- | --- |
| Owner / admin | Organization-wide inventory, sales, reporting and staff access |
| Store manager | Assigned-store sales and reconciliation, subordinate staff management |
| Inventory manager | Inventory, expiry and inventory reports without financial analytics |
| Cashier | Checkout, limited customer lookup and own sales |

Products and customers belong to the organization. A store assignment limits sales visibility but does not create a separate stock ledger per store. The server applies these boundaries independently of the navigation menu.

## Data and schema changes

[SQLAlchemy models](../backend/models.py) map organization membership through UserRole. Bill and BillItem capture the sale. Product stores the current quantity, InventoryTransaction records changes, and Reservation tracks a payment hold by bill. OfflineQueue stores a synchronized request's identity and fingerprint.

[Local initialization](../backend/demo.py) checks for a local development database and mock payments. On an empty database it creates the SQLAlchemy tables and default roles. It then runs [Alembic revisions](../backend/migrations/versions/) and seeds fictional records if the demo user is absent.

| Revision | Purpose |
| --- | --- |
| 0001 | Check the inherited schema against the baseline. A blank database needs bootstrap first. |
| 0002 | Add checkout reservations. |
| 0003 | Add nullable invoice snapshots, stock movement and approval evidence. Downgrade retains these fields. |
| 0004 | Add nullable `bills.guest_phone` for guest sales. Downgrade retains the column. |

New bills require a saved customer, a newly created customer or a validated guest mobile. Guest sales leave the customer ID empty and store the normalized mobile on the bill alone.

Older sales may lack a store or item snapshot. Historical data is left intact. A migration downgrade cannot substitute for a verified backup.

## Inventory and checkout

Product edits leave quantity alone. `PATCH /api/products/{id}/stock` handles add, subtract and set. A set includes the observed `expected_quantity` so a stale count can be rejected. [Inventory adjustments](../backend/services/inventory.py) lock the scoped product, reject invalid balances or a reduction below held units and record a signed movement with the actor and reference.

```mermaid
flowchart TD
    A[Submit cart to POST /api/bills] --> B{Known local ID?}
    B -->|Matching retry| R[Return existing bill]
    B -->|Conflicting payload| X[Reject request]
    B -->|New or absent| C[Check customer and create bill and priced lines]
    C --> D{Payment method}
    D -->|Recorded tender| V[Lock products and validate expiry and stock]
    D -->|Razorpay| H[Validate availability and hold units for 15 minutes]
    H --> M{Payment status}
    M -->|Uncertain| W[Keep hold and check again]
    M -->|Expired and confirmed uncaptured| L[Release hold]
    M -->|Verified capture| V
    V -->|Valid| F[Deduct units and record movements and finalization]
    V -->|Invalid direct sale| X
    V -->|Cannot fulfill captured payment| Q[Keep capture for manager reconciliation]
    F --> Z[Receipt and completed sale reporting]
```

[Bill creation](../backend/routes/bills.py) serializes retries with a PostgreSQL advisory lock on organization and local ID. A matching request returns the existing authorized bill. Razorpay requires that ID. A request without an ID cannot rely on this replay protection.

[Reservations](../backend/services/reservations.py) aggregate quantities and lock products in stable order. A hold reduces available units without reducing on-hand quantity. The local mock accepts only its bill-specific payment reference during the hold. External payment code checks order, capture status, amount and currency. Live processing is outside the demo.

[Finalization](../backend/services/billing.py) checks expiry in Asia/Kolkata, applies deductions and records who completed the bill. A captured payment uses a savepoint so a fulfillment conflict can roll back stock changes while retaining a reconciliation record. Closing a tab does not release a hold. There is no automatic refund.

## Reading reports

Reports & Analytics calls `GET /api/analytics`. The [report service](../backend/services/analytics.py) converts local date boundaries to UTC and aggregates finalized bills, excluding unfinished reservations. Store managers see store-scoped sales. Report totals include tax before credit notes. Stock levels and expiry buckets describe current organization inventory even when the sales filter covers a past month. For a demo, refresh **Today** after a sale and compare both the bill count and the amount.
