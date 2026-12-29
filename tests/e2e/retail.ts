import { expect, test as base, type Page } from "@playwright/test";
import { randomUUID } from "node:crypto";

export const test = base.extend<{ shop: Page }>({
  shop: async ({ page }, use) => {
    const api = page.request;
    const username = "shop" + randomUUID().slice(0, 8);
    const password = randomUUID();
    expect((await (await api.get("/api/plans")).json()).mock).toBe(true);
    const signup = await api.post("/api/auth/register-organization", {
      data: {
        organization: { name: "Fixture shop" },
        stores: [{ name: "Main" }],
        admin: {
          username,
          password,
          email: username + "@example.com",
          full_name: "Test Retailer",
        },
      },
    });
    expect(signup.status()).toBe(201);
    expect(
      (
        await api.post("/api/auth/login", { data: { username, password } })
      ).ok(),
    ).toBe(true);
    for (const [name, barcode, mrp, quantity_in_stock] of [
      ["Coffee", "PROD-001", 100, 50],
      ["Tea", "PROD-002", 50, 20],
      ["Juice", "PROD-003", 30, 0],
    ]) {
      expect(
        (
          await api.post("/api/products", {
            data: {
              name,
              barcode,
              mrp,
              quantity_in_stock,
              buying_cost: 15,
              category: "Beverages",
              expiry_date: "2030-10-12",
            },
          })
        ).ok(),
      ).toBe(true);
    }
    expect(
      (
        await api.post("/api/customers", { data: { name: "Sample Buyer" } })
      ).ok(),
    ).toBe(true);
    await page.goto("/barcode-scanner");
    await page.getByPlaceholder("Ready to scan...").waitFor();
    await use(page);
  },
});

export async function scan(page: Page, code = "PROD-001") {
  const field = page.getByPlaceholder("Ready to scan...");
  await field.fill(code);
  const response = page.waitForResponse((r) =>
    r.url().includes("/api/products/search/"),
  );
  await field.press("Enter");
  return response;
}
export async function add(page: Page, code = "PROD-001") {
  expect((await scan(page, code)).ok()).toBe(true);
  await page.getByText("Confirm & Add").click();
  await expect(page.getByText("Confirm & Add")).toHaveCount(0);
}
export async function checkout(page: Page) {
  await add(page);
  await page.goto("/checkout");
  await page.locator("#customerName").fill("Local buyer");
}
export async function pay(page: Page) {
  await page.getByText("Complete Purchase").click();
  await page.waitForURL("**/order-confirmation/*");
  await expect(page.getByText("Order Complete!")).toBeVisible();
  return (
    await page.request.get("/api/bills/" + page.url().split("/").pop())
  ).json();
}
export async function cart(page: Page) {
  return page.evaluate(() => {
    const key = Object.keys(localStorage).find(
      (k) => k.startsWith("pantrypal-cart:") && !k.endsWith("detached"),
    );
    return key ? JSON.parse(localStorage.getItem(key)!).state.items : [];
  });
}
