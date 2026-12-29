import { randomUUID } from "node:crypto";
import { test, expect } from "@playwright/test";

test.describe("Login Flow", () => {
  test("should display login page", async ({ page }) => {
    await page.goto("/login");

    await expect(page.locator('input[name=\"username\"]')).toBeVisible();
    await expect(page.locator('input[name=\"password\"]')).toBeVisible();
    await expect(page.locator('button[type=\"submit\"]')).toBeVisible();
  });

  test("should show error with invalid credentials", async ({ page }) => {
    await page.goto("/login");

    await page.fill('input[name=\"username\"]', "invalid");
    await page.locator("#password").fill(randomUUID());
    await page.click('button[type=\"submit\"]');

    // Should show error message
    await expect(
      page.locator("text=/Invalid username or password/i"),
    ).toBeVisible();
  });
});
