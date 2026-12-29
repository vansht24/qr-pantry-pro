import { expect, type Page } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { randomUUID } from "node:crypto";
import { test, add } from "./retail";

test.describe("Phase 1 @integrity", () => {
  const shot = async (p: Page, name: string) => {
    if (process.env.PANTRY_SCREENSHOTS)
      await p.screenshot({
        animations: "disabled",
        path: process.env.PANTRY_SCREENSHOTS + "/" + name + ".png",
      });
  };
  const bills = async (p: Page) => (await p.request.get("/api/bills")).json();
  const product = async (p: Page) =>
    (await p.request.get("/api/products/search/PROD-001")).json();
  async function quick(p: Page) {
    await p.goto("/quick-pos");
    await p.locator("input").first().fill("Coffee");
    await p.getByText("Coffee", { exact: true }).first().click();
  }
  async function choose(p: Page, index: number, label: string) {
    await p.getByRole("combobox").nth(index).click();
    await p.getByRole("option", { name: label }).click();
  }

  test("Editor cannot undo sale, current F2 and button agree, INR history and reconciliation", async ({
    shop: p,
  }) => {
    await p.setViewportSize({ width: 1440, height: 960 });
    const item = await product(p);
    const editor = await p.context().newPage();
    await editor.goto("/inventory/edit/" + item.id);
    await expect(editor.locator("#quantity_in_stock")).toHaveValue("50");
    await expect(editor.locator("#quantity_in_stock")).toBeDisabled();
    for (const keyboard of [true, false]) {
      await quick(p);
      await choose(p, 0, "Sample Buyer");
      await choose(p, 1, "Card");
      await p.locator("input[type=number]").first().fill("10");
      await p.locator("input[type=number]").last().fill("5");
      await shot(p, "pos");
      const done = p.waitForResponse(
        (r) =>
          r.url().endsWith("/api/bills") && r.request().method() === "POST",
      );
      if (keyboard)
        await p.evaluate(() => {
          for (let i = 0; i < 2; i++)
            window.dispatchEvent(new KeyboardEvent("keydown", { key: "F2" }));
        });
      else await p.getByRole("button", { name: /Checkout/ }).click();
      expect((await done).status()).toBe(201);
      await expect(p.getByText(/Sale Complete/).first()).toBeVisible();
      const rows = await bills(p);
      expect(rows).toHaveLength(keyboard ? 1 : 2);
      expect(rows[0]).toMatchObject({
        payment_method: "card",
        discount_amount: "10.00",
        tax_amount: "4.50",
        final_amount: "94.50",
      });
      expect(rows[0].customer_id).toBeTruthy();
    }
    await editor.fill("#brand", "New brand");
    await editor.locator("button[type=submit]").click();
    await editor.waitForURL("**/inventory");
    expect(await product(p)).toMatchObject({
      quantity_in_stock: 48,
      brand: "New brand",
    });
    await editor.close();
    await p.route(
      "**/api/payments/reconciliation",
      (r) => r.fulfill({ status: 503, json: { error: "unavailable" } }),
      { times: 1 },
    );
    await p.goto("/billing");
    await expect(
      p.getByText(/Payment reconciliation unavailable/),
    ).toBeVisible();
    await shot(p, "reconciliation");
    await p.getByText("Retry reconciliation").click();
    await expect(p.getByText(/No outstanding payments/)).toBeVisible();
    await p.getByRole("button", { name: "View", exact: true }).first().click();
    await expect(p.getByRole("dialog")).toContainText("Coffee");
    await shot(p, "invoice");
    const dl = p.waitForEvent("download");
    await p.getByRole("button", { name: /Professional PDF/ }).click();
    const pdf = await readFile(await (await dl).path(), "latin1");
    expect(pdf.startsWith("%PDF")).toBeTruthy();
    // Inspect jsPDF's uncompressed text drawing commands, not just the filename.
    for (const content of [
      "Fixture shop",
      "Main",
      "Sample Buyer",
      "Coffee",
      "INR 100.00",
      "INR 10.00",
      "INR 4.50",
      "INR 94.50",
    ])
      expect(pdf.includes("(" + content + ") Tj"), content).toBeTruthy();
    expect(pdf.includes("Unknown Product")).toBeFalsy();
  });

  test("Expiry warning, guest and expired item rejection across checkout screens", async ({
    shop: p,
  }) => {
    const item = await product(p);
    const path = "/api/products/" + item.id;
    const today = new Intl.DateTimeFormat("en-CA", {
      timeZone: "Asia/Kolkata",
    }).format(new Date());
    expect(
      (await p.request.put(path, { data: { expiry_date: today } })).ok(),
    ).toBeTruthy();
    await quick(p);
    await expect(p.getByText(/Expires today/)).toBeVisible();
    await shot(p, "expiry");
    await choose(p, 0, "Guest Customer");
    await p.getByLabel("Guest mobile").fill("9000000001");
    await p.keyboard.press("F2");
    await expect.poll(async () => (await bills(p)).length).toBe(1);
    expect((await bills(p))[0].customer_id).toBeNull();
    expect(
      (await p.request.put(path, { data: { expiry_date: "2020-01-01" } })).ok(),
    ).toBeTruthy();
    for (const route of ["/quick-pos", "/billing/new", "/checkout"]) {
      if (route === "/quick-pos") await quick(p);
      if (route === "/billing/new") {
        await p.goto(route);
        await p
          .getByText("Coffee", { exact: true })
          .locator("../..")
          .locator("button")
          .click();
      }
      if (route === "/checkout") {
        await p.goto("/barcode-scanner");
        await add(p);
        await p.goto(route);
      }
      await expect(p.getByText(/Expired — cannot sell/)).toBeVisible();
      await p.locator("#customer").click();
      await p.getByRole("option", { name: "Sample Buyer" }).click();
      const result = p.waitForResponse(
        (r) =>
          r.url().endsWith("/api/bills") && r.request().method() === "POST",
      );
      if (route === "/quick-pos") await p.keyboard.press("F2");
      else
        await p
          .getByRole("button", {
            name: route === "/checkout" ? "Complete Purchase" : "Create Bill",
          })
          .click();
      expect((await result).status()).toBe(409);
      await expect(p.getByText(/passed the sale cutoff/).first()).toBeVisible();
    }
    expect((await bills(p)).length).toBe(1);
    expect((await product(p)).quantity_in_stock).toBe(49);
  });

  test("Store manager invitation, staff controls, cashier checkout and restricted routes", async ({
    shop: p,
    browser,
  }) => {
    async function join(owner: Page, role: string) {
      const email = randomUUID() + "@example.com",
        password = "Q1!x" + randomUUID();
      const context = await browser.newContext({
        baseURL: "http://127.0.0.1:45892",
      });
      const page = await context.newPage();
      const invited = await owner.request.post("/api/auth/create-user", {
        data: { email, full_name: "Local " + role, phone: "9999999999", role },
      });
      expect(invited.status()).toBe(201);
      const url = new URL((await invited.json()).link);
      await page.goto(url.pathname + url.search);
      await page.getByPlaceholder("John Doe").fill("Local " + role);
      await page.getByPlaceholder("Enter a strong password").fill(password);
      await page.getByPlaceholder("Re-enter password").fill(password);
      await page.locator("button[type=submit]").click();
      await page.waitForURL("**/login");
      const login = async () => {
        await page.goto("/login");
        await page.fill("#username", email);
        await page.fill("#password", password);
        await page.locator("button[type=submit]").click();
        await page.waitForURL(
          role === "cashier"
            ? "**/billing"
            : role === "inventory_manager"
              ? "**/inventory"
              : "http://127.0.0.1:45892/",
        );
      };
      await login();
      return { page, login };
    }
    const { page: m } = await join(p, "store_manager");
    const { page: c, login } = await join(m, "cashier");
    await quick(c);
    await choose(c, 0, "Sample Buyer");
    await c.keyboard.press("F2");
    await expect.poll(async () => (await bills(c)).length).toBe(1);
    await c.goto("/reports");
    await expect(c.getByText("Access Denied")).toBeVisible();
    expect((await c.request.get("/api/analytics")).status()).toBe(403);
    await m.goto("/users");
    await expect(m.getByText("Local cashier", { exact: true })).toBeVisible();
    await expect(m.getByText("common.quickActions")).toHaveCount(0);
    for (const action of ["Deactivate", "Activate"]) {
      await m.getByRole("button", { name: "Manage Local cashier" }).click();
      const response = m.waitForResponse((r) =>
        r.url().endsWith("/" + action.toLowerCase()),
      );
      await m.getByRole("menuitem", { name: action }).click();
      expect((await response).ok()).toBeTruthy();
      await expect(m.locator("tbody")).toContainText(
        action === "Deactivate" ? "Inactive" : "Active",
      );
      if (action === "Deactivate") {
        expect((await c.request.get("/api/auth/me")).status()).toBe(401);
        await shot(m, "staff");
      }
    }
    await login();
    const { page: i } = await join(m, "inventory_manager");
    await i.goto("/reports");
    await expect(i.getByText("Inventory movement")).toBeVisible();
    await expect(i.getByText("Completed sales")).toHaveCount(0);
    await shot(i, "inventory-report");
    await i.goto("/qr-scanner");
    await i.fill("#manual-code", "PROD-001");
    await i.press("#manual-code", "Enter");
    await i.getByRole("button", { name: "Add", exact: true }).click();
    await expect
      .poll(async () => (await product(i)).quantity_in_stock)
      .toBe(50);
    const moves = await (
      await i.request.get("/api/inventory-transactions")
    ).json();
    const me = (await (await i.request.get("/api/auth/me")).json()).user;
    expect(moves[0]).toMatchObject({ actor_id: me.id, delta: 1 });
    await i.context().close();
    await c.context().close();
    await m.context().close();
  });

  test("Offline queue rechecks expiry on reconnection", async ({ shop: p }) => {
    const item = await product(p);
    await quick(p);
    await choose(p, 0, "Guest Customer");
    await p.getByLabel("Guest mobile").fill("9000000001");
    await p.context().setOffline(true);
    await expect(p.getByText(/Offline Mode/).first()).toBeVisible();
    await p.keyboard.press("F2");
    await expect(p.getByText(/Bill Queued/)).toBeVisible();
    // The independent API request models a second terminal correcting the date.
    expect(
      (
        await p.request.put("/api/products/" + item.id, {
          data: { expiry_date: "2020-01-01" },
        })
      ).ok(),
    ).toBeTruthy();
    const sync = p.waitForResponse(
      (r) => r.url().endsWith("/api/bills") && r.request().method() === "POST",
    );
    await p.context().setOffline(false);
    expect((await sync).status()).toBe(409);
    await expect(
      p.getByText("Offline sale rejected", { exact: true }),
    ).toBeVisible();
    expect(await bills(p)).toHaveLength(0);
    expect((await product(p)).quantity_in_stock).toBe(50);
  });
});
