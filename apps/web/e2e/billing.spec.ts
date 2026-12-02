import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

// Real API + database. The E2E workspace predates Phase 19, so it sits on the Internal
// plan (unlimited, never invoiced). We only preview a change — we never apply one, so
// other specs keep every feature.

test.describe("Billing", () => {
  test("subscription panel, live meters, plan preview and invoices", async ({ page }) => {
    test.setTimeout(90_000);
    await page.goto("/billing");
    await expect(page.getByRole("heading", { name: "Billing & plans", level: 1 })).toBeVisible();
    await expect(page.getByRole("region", { name: "Subscription panel" })).toBeVisible();
    await expect(page.getByRole("region", { name: "Entitlements" })).toBeVisible();
    await page.evaluate(() => window.scrollTo(0, 0));
    expect(
      (await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze()).violations,
    ).toEqual([]);

    await page.getByRole("tab", { name: "Usage" }).click();
    await expect(page.getByRole("region", { name: "Meters" })).toBeVisible();
    await expect(page.getByRole("meter", { name: "Call minutes used" })).toBeVisible();

    await page.getByRole("tab", { name: "Plans & add-ons" }).click();
    await page.getByRole("button", { name: "Preview change to Starter" }).click();
    await expect(page.getByRole("region", { name: /^Change: / })).toBeVisible();
    await page.getByRole("button", { name: "Discard preview" }).click();
    await expect(page.getByRole("region", { name: /^Change: / })).toHaveCount(0);
    await page.evaluate(() => window.scrollTo(0, 0));
    expect(
      (await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze()).violations,
    ).toEqual([]);

    await page.getByRole("tab", { name: "Invoices" }).click();
    await expect(page.getByRole("region", { name: "Invoices" })).toBeVisible();
  });
});
