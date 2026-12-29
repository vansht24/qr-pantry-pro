import { expect } from "@playwright/test";
import { test } from "./retail";

test("Reports loads real sales, supports ranges and fits mobile and tablet", async ({
  shop: p,
}) => {
  const errors: string[] = [];
  p.on("pageerror", (e) => errors.push(e.name));
  await p.route(
    "**/api/analytics?*",
    (r) => r.fulfill({ status: 503, json: { error: "Unavailable" } }),
    { times: 2 },
  );
  await p.goto("/reports");
  await expect(
    p.getByRole("status", { name: "Loading analytics" }),
  ).toBeVisible();
  await expect(p.getByText(/Analytics could not be loaded/)).toBeVisible();
  await p.getByRole("button", { name: "Try again" }).click();

  await expect(p.getByText(/No completed sales/)).toBeVisible();
  await expect(p.getByText("Current inventory")).toBeVisible();
  const coffee = await (
    await p.request.get("/api/products/search/PROD-001")
  ).json();
  expect(
    (
      await p.request.post("/api/bills", {
        data: { guest_phone: "9000000001", items: [{ product_id: coffee.id, quantity: 2 }] },
      })
    ).ok(),
  ).toBe(true);
  await p.getByLabel("Refresh analytics").click();
  await expect(
    p.locator('[data-chart="revenue"] .recharts-area'),
  ).toBeVisible();
  await expect(
    p.locator('[data-chart="billCount"] .recharts-bar-rectangle'),
  ).toHaveCount(30);
  await expect(p.locator('[data-chart="products"]')).toContainText("Coffee");
  await expect(p.locator('[data-chart="distribution"] svg')).toHaveCount(4);
  for (const label of ["Weekly", "Monthly", "Daily"]) {
    await p.getByRole("button", { name: label }).click();
    await expect(p.getByRole("button", { name: label })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  }
  for (const period of ["1", "7", "month", "last_month", "30"]) {
    const response = p.waitForResponse((r) =>
      r.url().includes("/api/analytics?"),
    );
    await p.getByLabel("Report period").selectOption(period);
    const data = await (await response).json();
    expect(data.totalBills).toBe(period === "last_month" ? 0 : 1);
    await expect(
      p.getByText("Sales revenue", { exact: true }).locator(".."),
    ).toContainText(period === "last_month" ? "₹0" : "₹200");
  }
  for (const width of [1440, 820, 390]) {
    await p.setViewportSize({ width, height: 850 });
    await expect(p.locator('[data-chart="revenue"] svg')).toBeVisible();
    expect(
      await p.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
  }
  await p.getByLabel("Report period").selectOption("custom");
  await p.getByLabel("From", { exact: true }).fill("2024-02-29");
  await p.getByLabel("To", { exact: true }).fill("2024-02-28");
  await expect(p.getByText(/Select a start/)).toBeVisible();
  await p.getByLabel("To", { exact: true }).fill("2024-02-29");
  await expect(p.getByText(/No completed sales/)).toBeVisible();
  const download = p.waitForEvent("download");
  await p.getByRole("button", { name: "Export" }).click();
  const report = await download;
  expect(report.suggestedFilename()).toBe(
    "pantrypal-analytics-2024-02-29-2024-02-29.txt",
  );
  expect(await report.failure()).toBeNull();
  expect(errors).toEqual([]);
});
