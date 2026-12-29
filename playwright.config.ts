import { defineConfig } from "@playwright/test";

const baseURL = "http://127.0.0.1:45892";
export default defineConfig({
  testDir: "./tests",
  testMatch: ["e2e/*.spec.ts", "integration/checkout-*.spec.ts"],
  workers: 2,
  timeout: 30000,
  reporter: "list",
  use: {
    baseURL,
    launchOptions: {
      executablePath: process.env.CHROME_PATH,
      args: ["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"],
    },
  },
  webServer: {
    command: "python -m backend.tests.browser_server",
    url: baseURL + "/health/ready",
    reuseExistingServer: false,
    env: { APP_BASE_URL: baseURL, CORS_ORIGINS: baseURL, PAYMENT_MODE: "mock" },
  },
});
