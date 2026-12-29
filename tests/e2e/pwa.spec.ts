import { test, expect } from "@playwright/test";
import { test as retail } from "./retail";

test.describe("PWA and Static Assets", () => {
  test("should have a manifest file with correct details", async ({ page }) => {
    const response = await page.goto("/manifest.webmanifest");
    expect(response?.status()).toBe(200);
    if (response?.status() === 200) {
      const manifest = await response?.json();
      expect(manifest.name).toBe("PantryPal");
      expect(manifest.theme_color).toBe("#0f172a");
      expect(manifest.icons).toBeDefined();
      expect(manifest.icons.length).toBeGreaterThan(0);
    }
  });

  test("should handle service worker registration potential", async ({
    page,
  }) => {
    await page.goto("/");
    await page.waitForFunction(async () =>
      Boolean((await navigator.serviceWorker.getRegistration())?.active),
    );
  });
});

test.describe("Professional UI Features", () => {
  retail(
    "shows the new bill action to an authenticated retailer",
    async ({ shop }) => {
      await shop.goto("/billing");
      await expect(
        shop.getByRole("link", { name: /New Bill/i }).first(),
      ).toBeVisible();
    },
  );
});
