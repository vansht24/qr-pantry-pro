import { expect } from "@playwright/test";
import { test, add, checkout, cart, pay } from "./retail";

test("SC01: Complete checkout flow - from barcode to confirmation", async ({
  shop: p,
}) => {
  await checkout(p);
  const bill = await pay(p);
  expect(bill.finalized_at).toBeTruthy();
  expect(bill.items[0].product_name).toBe("Coffee");
});

test("SC02: Checkout with multiple items and quantity adjustments", async ({
  shop: p,
}) => {
  await add(p);
  await add(p, "PROD-002");
  await p.goto("/checkout");
  await p.getByRole("button", { name: "+", exact: true }).first().click();
  await p.locator("#customerName").fill("Buyer");
  const bill = await pay(p);
  expect(bill.items).toHaveLength(2);
  expect(bill.items.reduce((n, i) => n + i.quantity, 0)).toBe(3);
});

test("SC03: Checkout with discount and tax calculations", async ({
  shop: p,
}) => {
  await checkout(p);
  await p.locator("#discount").fill("10");
  await p.locator("#tax").fill("5");
  const b = await pay(p);
  expect(b.total_amount).toBe(94.5);
  expect(b.tax_amount).toBe(4.5);
});

test("SC04: Payment method selection and processing", async ({ shop: p }) => {
  await checkout(p);
  await p.locator("#paymentMethod").click();
  await p.getByRole("option", { name: "Razorpay" }).click();
  expect((await pay(p)).payment_method).toBe("razorpay");
});

test("SC05: Cart persistence across page refresh", async ({ shop: p }) => {
  await checkout(p);
  await p.reload();
  await expect(p.getByText("Coffee", { exact: true })).toBeVisible();
  expect((await cart(p))[0].quantity).toBe(1);
});

test("SC06: Empty cart validation", async ({ shop: p }) => {
  await p.goto("/checkout");
  await expect(p.getByText("Cart is Empty")).toBeVisible();
  await expect(p.getByText("Complete Purchase")).toHaveCount(0);
});

test("SC07: Order confirmation receipt details", async ({ shop: p }) => {
  await checkout(p);
  const bill = await pay(p);
  await expect(
    p.getByText(bill.bill_number, { exact: false }).first(),
  ).toBeVisible();
  await expect(p.getByText("Coffee", { exact: true }).first()).toBeVisible();
  expect(bill.customer.name).toBe("Local buyer");
});

test("SC08: PDF download functionality", async ({ shop: p }) => {
  await checkout(p);
  await pay(p);
  const download = p.waitForEvent("download");
  await p.getByText("Download PDF").click();
  const file = await download;
  expect(file.suggestedFilename()).toMatch(/\.pdf$/);
  expect(await file.failure()).toBeNull();
});

test("SC09: Customer selection - existing and new", async ({ shop: p }) => {
  await checkout(p);
  await p.locator("#customerName").fill("");
  await p.locator("#customer").click();
  await p.getByRole("option", { name: "Sample Buyer" }).click();
  expect((await pay(p)).customer.name).toBe("Sample Buyer");
});

test("SC10: Responsive design on mobile checkout", async ({ shop: p }) => {
  await p.setViewportSize({ width: 390, height: 844 });
  await checkout(p);
  expect(
    await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
  ).toBe(true);
  await pay(p);
});

test("ERR01: Invalid discount percentage", async ({ shop: p }) => {
  await checkout(p);
  await p.locator("#discount").fill("101");
  await expect(p.locator("#discount:invalid")).toHaveCount(1);
  await expect(p.getByText("Complete Purchase")).toBeDisabled();
});

test("ERR02: Invalid tax percentage", async ({ shop: p }) => {
  await checkout(p);
  await p.locator("#tax").fill("-5");
  await expect(p.locator("#tax:invalid")).toHaveCount(1);
  await expect(p.getByText("Complete Purchase")).toBeDisabled();
});

test("ERR03: Reject anonymous checkout and show guest details", async ({ shop: p }) => {
  await add(p);
  await p.goto("/checkout");
  const submit = p.getByText("Complete Purchase");
  await submit.click();
  await expect(p.getByText("Select a customer", { exact: true }).first()).toBeVisible();
  await p.locator("#customer").click();
  await p.getByRole("option", { name: "Guest Customer" }).click();
  const mobile = p.getByLabel("Guest mobile");
  await submit.click();
  await expect(p.getByText("Guest mobile required").first()).toBeVisible();
  await mobile.fill("1234567890");
  await submit.click();
  expect(await (await p.request.get("/api/bills")).json()).toHaveLength(0);
  await mobile.fill("+91 9000000001");
  const bill = await pay(p);
  expect(bill.customer).toBeNull();
  expect(bill.guest_phone).toBe("+919000000001");
  await expect(p.getByText(bill.guest_phone)).toBeVisible();
  await p.goto("/billing");
  await expect(p.locator("tbody")).toContainText(bill.guest_phone);
  await p.getByRole("button", { name: "View", exact: true }).first().click();
  await expect(p.getByRole("dialog")).toContainText(bill.guest_phone);
  const download = p.waitForEvent("download");
  await p.getByRole("button", { name: /Professional PDF/ }).click();
  const { readFile } = await import("node:fs/promises");
  const content = await readFile(await (await download).path(), "latin1");
  expect(content).toContain(bill.guest_phone);
});
