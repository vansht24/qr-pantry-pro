import { test, expect } from "@playwright/test";
import { localRetail } from "./localRetail";

let shop: Awaited<ReturnType<typeof localRetail>>;
test.beforeAll(async () => {
  shop = await localRetail();
});
test.afterAll(async () => {
  await shop.api.dispose();
});

test("BILL01: Create bill with items", async () => {
  const b = await shop.bill();
  expect(b.final_amount).toBe("100.00");
  expect(b.finalized_at).toBeTruthy();
});
test("BILL02: Bill calculations are accurate", async () => {
  const b = await (
    await shop.sell({ discount_percent: 10, tax_percent: 5 })
  ).json();
  expect(b.final_amount).toBe("94.50");
});
test("BILL03: Create bill with multiple items and validate structure", async () => {
  const b = await (
    await shop.sell({ items: [...shop.items, ...shop.items] })
  ).json();
  expect(
    (await (await shop.api.get("/api/bills/" + b.id)).json()).items,
  ).toHaveLength(2);
});
test("BILL04: Empty bill should fail validation", async () => {
  expect((await shop.sell({ items: [] })).status()).toBe(400);
});
test("BILL05: Bill with missing customer should fail", async () => {
  expect(
    (
      await shop.sell({ customer_id: "00000000-0000-0000-0000-000000000001" })
    ).status(),
  ).toBe(404);
});
test("PAY01: Process cash payment", async () => {
  const b = await shop.bill("cash");
  const r = await shop.pay(b.id, "cash");
  expect((await r.json()).success).toBe(true);
});
test("PAY02: Process card payment", async () => {
  const b = await shop.bill("card");
  const r = await shop.pay(b.id, "card");
  expect((await r.json()).success).toBe(true);
});
test("PAY03: Process UPI payment", async () => {
  const b = await shop.bill("upi");
  const r = await shop.pay(b.id, "upi");
  expect((await r.json()).success).toBe(true);
});
test("PAY04: Process Razorpay payment", async () => {
  const b = await shop.bill("razorpay");
  const r = await shop.pay(b.id, "razorpay");
  expect((await r.json()).success).toBe(true);
});
test("PAY05: Payment amount validation", async () => {
  expect((await shop.pay((await shop.bill()).id, "cash", 99)).status()).toBe(
    400,
  );
});
test("PAY06: Invalid payment method", async () => {
  expect((await shop.pay((await shop.bill()).id, "invalid")).status()).toBe(
    400,
  );
});
test("PAY07: Pending Razorpay cannot be bypassed with cash", async () => {
  const b = await shop.bill("razorpay");
  expect((await shop.pay(b.id, "cash")).status()).toBe(409);
});
test("PAY08: Duplicate settlement has one inventory movement", async () => {
  const b = await shop.bill("razorpay");
  for (let i = 0; i < 2; i++)
    expect((await shop.pay(b.id, "razorpay")).ok()).toBe(true);
  const movements = await (
    await shop.api.get("/api/inventory-transactions")
  ).json();
  expect(movements.filter((m) => m.reference_id === b.id)).toHaveLength(1);
});
test("HIST01: Retrieve bill by ID", async () => {
  const b = await shop.bill();
  expect(
    (await (await shop.api.get("/api/bills/" + b.id)).json()).bill_number,
  ).toBe(b.bill_number);
});
test("HIST02: List bills for organization", async () => {
  const b = await shop.bill();
  expect(
    (await (await shop.api.get("/api/bills")).json()).some(
      (x) => x.id === b.id,
    ),
  ).toBe(true);
});
test("HIST03: Get payment history for bill", async () => {
  const b = await shop.bill();
  expect(
    (await (await shop.api.get("/api/bills/" + b.id + "/payments")).json())
      .state,
  ).toBe("finalized");
});
test("EMAIL01: Unconfigured receipt delivery is explicit", async () => {
  expect(
    (
      await shop.api.post(
        "/api/bills/" + (await shop.bill()).id + "/email-receipt",
        { data: { email: "buyer@example.com" } },
      )
    ).status(),
  ).toBe(501);
});
test("EMAIL02: Invalid address cannot trigger delivery", async () => {
  expect(
    (
      await shop.api.post(
        "/api/bills/" + (await shop.bill()).id + "/email-receipt",
        { data: { email: "invalid" } },
      )
    ).status(),
  ).toBe(501);
});
test("CART01: Retrieve products for cart population", async () => {
  expect((await (await shop.api.get("/api/products")).json())[0].id).toBe(
    shop.product.id,
  );
});
test("CART02: Search product by barcode", async () => {
  expect((await (await shop.search()).json()).id).toBe(shop.product.id);
});
test("CART03: Validate product availability before checkout", async () => {
  expect(
    (
      await shop.sell({
        items: [{ product_id: shop.product.id, quantity: 5001 }],
      })
    ).status(),
  ).toBe(400);
});
test("SEC01: Cannot access bills from different organization", async () => {
  const other = await localRetail();
  try {
    expect(
      (await other.api.get("/api/bills/" + (await shop.bill()).id)).status(),
    ).toBe(404);
  } finally {
    await other.api.dispose();
  }
});
test("SEC02: Payment endpoint requires authentication", async ({ request }) => {
  expect(
    (
      await request.post("/api/bills/" + (await shop.bill()).id + "/payment", {
        data: { method: "cash", amount: 100 },
      })
    ).status(),
  ).toBe(401);
});
test("SEC03: Bill creation requires authentication", async ({ request }) => {
  expect(
    (
      await request.post("/api/bills", { data: { items: shop.items } })
    ).status(),
  ).toBe(401);
});
