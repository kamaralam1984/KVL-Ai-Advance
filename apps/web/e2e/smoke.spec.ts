import { expect, test } from "@playwright/test";

const SHOTS = process.env.SCREENSHOT_DIR;

test("root redirects to the Control Center and shows live system health", async ({
  page,
}, info) => {
  await page.goto("/");
  await expect(page).toHaveURL(/\/control-center$/);
  await expect(page.getByRole("heading", { level: 1, name: "Control Center" })).toBeVisible();
  const health = page.locator("section", {
    has: page.getByRole("heading", { name: "System health" }),
  });
  // Frontend → API → database round trip, scoped to the active workspace.
  const db = health.getByRole("listitem").filter({ hasText: "Database" });
  await expect(db).toContainText(/Responding in \d+ ms/);
  await expect(db).toContainText("Operational");
  await expect(
    health.getByRole("listitem").filter({ hasText: "Workspace data isolation" }),
  ).toContainText("Operational");
  if (SHOTS)
    await page.screenshot({
      path: `${SHOTS}/control-center-${info.project.name}.png`,
      fullPage: true,
    });
});

test("no horizontal page overflow", async ({ page }) => {
  await page.goto("/control-center");
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  expect(overflow).toBeLessThanOrEqual(1);
});

test("navigation reaches a planned module page", async ({ page, isMobile }, info) => {
  await page.goto("/control-center");
  if (isMobile || (page.viewportSize()?.width ?? 0) < 1024) {
    await page.getByRole("button", { name: "Open navigation menu" }).click();
    await page
      .getByRole("dialog", { name: "Navigation" })
      .getByRole("link", { name: /Call Flow & IVR/ })
      .click();
  } else {
    await page
      .getByRole("navigation", { name: "Modules" })
      .getByRole("link", { name: /Call Flow & IVR/ })
      .click();
  }
  await expect(page).toHaveURL(/\/modules\/call-flow$/);
  await expect(page.getByText("This module is not available yet")).toBeVisible();
  await expect(page.getByText("Planned · Not yet scheduled")).toBeVisible();
  if (SHOTS && info.project.name === "desktop")
    await page.screenshot({ path: `${SHOTS}/planned-module.png` });
});

test("keyboard users can skip to content", async ({ page }) => {
  await page.goto("/control-center");
  await page.keyboard.press("Tab");
  const skip = page.getByRole("link", { name: "Skip to content" });
  await expect(skip).toBeFocused();
});

test("unknown routes render the 404 page", async ({ page }) => {
  const res = await page.goto("/definitely-not-a-page");
  expect(res?.status()).toBe(404);
  await expect(page.getByRole("heading", { name: "Page not found" })).toBeVisible();
});

test("design system reference renders", async ({ page }, info) => {
  await page.goto("/design-system");
  await expect(page.getByRole("heading", { level: 1, name: "Design System" })).toBeVisible();
  await page.getByRole("tab", { name: "Forms" }).click();
  await expect(page.getByLabel("Business name")).toBeVisible();
  if (SHOTS && info.project.name === "desktop")
    await page.screenshot({ path: `${SHOTS}/design-system.png`, fullPage: true });
});
