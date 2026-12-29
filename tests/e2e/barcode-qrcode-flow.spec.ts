import { expect } from "@playwright/test";
import { test, add, checkout, cart, pay, scan } from "./retail";

test("BQ01: Barcode scan data flow to cart store", async ({ shop: p }) => {
  await add(p);
  const items = await cart(p);
  expect(items[0].product.name).toBe("Coffee");
  expect(items[0].quantity).toBe(1);
});

test("BQ02: QR Code scan - product data validation", async ({ shop: p }) => {
  const product = await (
    await p.request.get("/api/products/search/PROD-001")
  ).json();
  const qr = await (
    await p.request.post("/api/products/" + product.id + "/generate-qr")
  ).json();
  expect(qr.qr_code_image).toMatch(/^data:image/);
  await add(p, qr.qr_code);
  expect((await cart(p))[0].product_id).toBe(product.id);
});

test("BQ03: Multiple barcode scans maintain correct data", async ({
  shop: p,
}) => {
  await add(p);
  await add(p, "PROD-002");
  expect((await cart(p)).map((i) => i.product.name)).toEqual(["Coffee", "Tea"]);
});

test("BQ04: Barcode data persists in localStorage", async ({ shop: p }) => {
  await add(p);
  await p.reload();
  await p.getByPlaceholder("Ready to scan...").waitFor();
  expect((await cart(p))[0].product.barcode).toBe("PROD-001");
});

test("BQ05: Duplicate barcode scan increments quantity", async ({
  shop: p,
}) => {
  await add(p);
  await add(p);
  const c = await cart(p);
  expect(c).toHaveLength(1);
  expect(c[0].quantity).toBe(2);
});

test("BQ06: Barcode scan with invalid/not found product", async ({
  shop: p,
}) => {
  expect((await scan(p, "NOT-A-PRODUCT")).status()).toBe(404);
  await expect(p.getByText("Product Not Found").first()).toBeVisible();
  expect(await cart(p)).toHaveLength(0);
});

test("BQ07: Barcode scan - stock validation", async ({ shop: p }) => {
  await scan(p, "PROD-003");
  await expect(p.getByText("Confirm & Add")).toBeDisabled();
  expect(await cart(p)).toHaveLength(0);
});

test("BQ08: Barcode data accuracy - price and batch tracking", async ({
  shop: p,
}) => {
  await add(p);
  const item = (await cart(p))[0];
  expect(item.unit_price).toBe(100);
  expect(item.product.expiry_date).toBe("2030-10-12");
  expect(item.product_id).toBe(item.product.id);
});

test("BQ09: QR code format variations handling", async ({ shop: p }) => {
  const product = await (await scan(p)).json();
  await add(p, JSON.stringify({ id: product.id }));
  await add(p, product.id);
  expect((await cart(p))[0].quantity).toBe(2);
});

test("BQ10: Barcode scan - network retry on failure", async ({ shop: p }) => {
  await p.route(
    "**/api/products/search/**",
    (r) => r.fulfill({ status: 503, json: { error: "Unavailable" } }),
    { times: 1 },
  );
  expect((await scan(p)).status()).toBe(503);
  await add(p);
  expect(await cart(p)).toHaveLength(1);
});

test("BQ11: Cart data integrity after checkout", async ({ shop: p }) => {
  await checkout(p);
  await pay(p);
  expect(await cart(p)).toHaveLength(0);
  expect(
    (await (await p.request.get("/api/products/search/PROD-001")).json())
      .quantity_in_stock,
  ).toBe(49);
});

test("PERF01: Barcode scan response time < 500ms", async ({ shop: p }) => {
  const start = Date.now();
  expect((await scan(p)).ok()).toBe(true);
  await expect(p.getByText("Confirm & Add")).toBeVisible();
  expect(Date.now() - start).toBeLessThan(500);
});

test("PERF02: Multiple scans without memory leak", async ({ shop: p }) => {
  for (let n = 0; n < 12; n++) await add(p);
  const items = await cart(p);
  expect(items).toHaveLength(1);
  expect(items[0].quantity).toBe(12);
  expect(await p.locator('input[placeholder="Ready to scan..."]').count()).toBe(
    1,
  );
});
