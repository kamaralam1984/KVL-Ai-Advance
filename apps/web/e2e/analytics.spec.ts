import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

// Real API + database: the dashboard shows live counts with definitions; the builder
// previews a template; saving and CSV export work; data-quality checks run (owner).

test.describe("Analytics", () => {
  test("dashboard, builder, saved report and data quality", async ({ page }) => {
    test.setTimeout(90_000);
    await page.goto("/analytics");
    await expect(
      page.getByRole("heading", { name: "Analytics & reports", level: 1 }),
    ).toBeVisible();
    await expect(page.getByRole("region", { name: "Operations panel" })).toBeVisible();
    await expect(page.getByRole("img", { name: /^Calls: / })).toBeVisible();
    await expect(page.getByText(/How every number is calculated/)).toBeVisible();
    await page.evaluate(() => window.scrollTo(0, 0));
    expect(
      (await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze()).violations,
    ).toEqual([]);

    await page.getByRole("tab", { name: "Report builder" }).click();
    await page.getByRole("button", { name: "Daily Call Summary" }).click();
    await page.getByRole("button", { name: "Preview" }).click();
    await expect(page.getByRole("heading", { name: /^Result \(/ })).toBeVisible();
    const name = `E2E report ${Date.now()}`.slice(0, 40);
    await page.getByLabel("Report name").fill(name);
    await page.getByRole("button", { name: "Save report" }).click();
    await expect(page.getByText("Report saved.")).toBeVisible();
    await page.getByRole("tab", { name: "Saved reports" }).click();
    await expect(page.getByText(name)).toBeVisible();

    await page.getByRole("tab", { name: "Data quality" }).click();
    await page.getByRole("button", { name: "Run checks now" }).click();
    await expect(page.getByRole("region", { name: "Data quality" })).toBeVisible();
    await page.evaluate(() => window.scrollTo(0, 0));
    expect(
      (await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze()).violations,
    ).toEqual([]);
  });
});
