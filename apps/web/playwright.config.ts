import { defineConfig, devices } from "@playwright/test";

import { AUTH_FILE } from "./e2e/support";

/**
 * Smoke/E2E tests against a running stack (docker compose, or `next start` + API).
 * WEB_URL defaults to the local web app.
 */
export default defineConfig({
  testDir: "./e2e",
  outputDir: "./test-results",
  fullyParallel: true,
  // Local default is serial: Argon2 hashing + per-request SSR + several browsers can
  // starve a busy dev machine. Override with --workers=N. CI uses Playwright's default.
  workers: process.env.CI ? undefined : 1,
  // Every page is server-rendered per request (CSP nonce + session check); allow headroom.
  timeout: 60_000,
  expect: { timeout: 15_000 },
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: process.env.WEB_URL ?? "http://localhost:3000",
    trace: "retain-on-failure",
  },
  projects: [
    // Registers + verifies one user (via Mailpit) and stores its signed-in session.
    { name: "setup", testMatch: /auth\.setup\.ts/ },
    {
      name: "desktop",
      dependencies: ["setup"],
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 1600, height: 1000 },
        storageState: AUTH_FILE,
      },
    },
    {
      name: "tablet",
      dependencies: ["setup"],
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 900, height: 1100 },
        storageState: AUTH_FILE,
      },
    },
    {
      name: "mobile",
      dependencies: ["setup"],
      use: { ...devices["Pixel 7"], storageState: AUTH_FILE },
    },
  ],
});
