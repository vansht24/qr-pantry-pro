# A sale from shelf to report

**Run time 2 minutes 45 seconds.** Start the [local demo](development.md) before presenting. Use a fresh browser profile, fictional records and a single cashier. Keep the local password and any downloaded files off screen. This walkthrough saves a product and a bill. Use the separate portfolio stack if you want to keep an existing demo unchanged.

## Live walkthrough

| Time | Show | Say |
| --- | --- | --- |
| 0:00–0:20 | Sign in as the seeded demo retailer. Open Dashboard. | “A small shop needs to know what it can sell today and what changed after checkout. I'll follow one item through both views.” |
| 0:20–0:35 | Open Reports & Analytics, choose **Today**, note completed sales and revenue. | “These figures give us a starting point. We'll check the change after one purchase.” |
| 0:35–1:05 | In Inventory → Add Product, enter **Portfolio Tea**, Beverages, MRP ₹100, cost ₹60, initial stock 8 and expiry five days ahead. Save and find the row. | “Receiving stock gives us eight units. Editing a name or price later leaves the live count alone. Stock corrections are recorded separately.” |
| 1:05–1:25 | Show the quantity and open Expiry Alerts. Find the new product under upcoming expiry. | “This item is still sellable. The API checks the cutoff again when a bill is completed.” |
| 1:25–1:55 | Open Quick POS online. Search for the tea and add one. Choose a seeded customer and use cash, zero discount and 5% tax. Check ₹105, then press **Checkout** once. | “This is a simulated counter sale. Quick POS records cash. The server checks the cart and stock before recording a completed bill.” |
| 1:55–2:20 | Select **View Bills**, find the new row and choose **View**. Show **Professional PDF**. Return to Inventory and find seven units. | “The bill shows ₹100 for the tea and ₹5 tax. Opening the invoice again leaves the quantity at seven.” |
| 2:20–2:45 | Return to **Today** and refresh the report. Compare against the starting values. | “One more completed sale, ₹105 more revenue and one fewer unit. These three checks tell us the sale reached both inventory and reporting.” |

For a repeat run use a new fictional product suffix. If the UI says **Bill Queued**, reconnect and verify synchronization before claiming completion. If the totals differ, check the filter, tax, time boundary and concurrent sales. Do not resubmit to make the numbers match.

**Optional payment demonstration.** For a separate simulated online sale, open Barcode Scanner, type `PP0001` and press Enter. Check stock and expiry, choose **Confirm & Add**, then **View Cart** → select a seeded customer → **Razorpay** → **Complete Purchase**. Show the confirmation and bill. This adds another sale. Skip it when comparing the single-sale totals above.

## Résumé

Built PantryPal, a React and PostgreSQL retail demo, and migrated its Express API to Python and FastAPI. Used SQLAlchemy transactions, role checks and automated browser tests to verify inventory, checkout and reporting.

## Portfolio description

I built PantryPal to explore how a retailer can track expiring stock and complete a sale without losing the connection between the bill and inventory. I migrated the backend from Express to FastAPI while retaining the TypeScript frontend. The project uses PostgreSQL transactions to coordinate stock movements, handles retries with stable checkout identifiers and separates captured payments that need review from completed sales. I used AI assistance during development and validated the workflows with local fixtures, API tests and browser checks. Docker Compose makes it possible to demonstrate the project without live payment or messaging accounts.

## Five interview talking points

1. **Migration.** Show how the React client relies on response field names, timestamps and numeric formatting. Point to `backend/tests/express_contracts.json`.
2. **Concurrency.** Walk through two cashiers trying to sell the last unit, using product locks and held quantities.
3. **Time.** Explain how UTC storage and an Asia/Kolkata business day affect expiry and daily revenue.
4. **Authorization.** Contrast a cashier's own bill history with a manager's store scope and organization-wide product data.
5. **Verification.** Trace the same action through the UI, invoice, remaining stock and report, using an isolated test database.

## Questions to rehearse

**Why keep PostgreSQL during the migration?** The schema already represented the business. Keeping it let me focus on API compatibility and use database transactions and row locks across related writes.

**What if a checkout response is lost?** Quick POS sends a stable local ID. The server checks the organization and request fingerprint. A matching retry returns the authorized bill, while a different payload under the same ID conflicts.

**Why reserve instead of immediately subtracting stock?** A payment can be interrupted. A hold reduces availability while the physical count stays unchanged. The 15-minute deadline triggers verification. Uncertain external payments keep the hold.

**What happens if payment succeeds but fulfillment fails?** A savepoint allows failed stock changes to roll back. The payment reference remains available for manager reconciliation. The application does not issue an automatic refund.

**Can I use a past report as last month's closing stock?** No. The date filter describes sales and movements. Stock and expiry cards describe the current inventory.

## Manual screenshot list

Capture a clean application window with fictional data. Hide the browser address bar on any page containing identifiers, close notifications and inspect every image before sharing. Never capture settings, login secrets, invitation links or real customer details.

- Dashboard at desktop width, then Inventory at mobile width.
- Product details with eight units and the upcoming expiry alert.
- Quick POS with one tea and the ₹105 total before checkout.
- Invoice line and tax breakdown cropped to exclude contact information.
- The updated seven-unit row and a matching **Today** report.
- Optional mock checkout confirmation with payment references cropped out.
