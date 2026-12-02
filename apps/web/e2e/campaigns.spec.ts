import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const SHOTS = process.env.SCREENSHOT_DIR;

// Real API + database. Campaigns themselves place no calls (execution is the Phase 14 console). Leads in the E2E workspace
// have no recorded consent, so the audience must exclude them and validation must block.

test.describe("Campaign Manager", () => {
  test("draft → audience snapshot → readiness blocks without consent; no execution data", async ({
    page,
  }) => {
    test.setTimeout(90_000);
    const stamp = `${Date.now()}${Math.floor(Math.random() * 1000)}`;
    await page.goto("/campaigns");
    await expect(page.getByRole("heading", { name: "Campaign Manager", level: 1 })).toBeVisible();
    await expect(page.getByText(/execution console/).first()).toBeVisible();

    await page.getByRole("tab", { name: "Campaigns" }).click();
    await page.getByRole("button", { name: "New campaign" }).click();
    const dialog = page.getByRole("dialog", { name: "New campaign" });
    await dialog.getByLabel("Campaign name").fill(`E2E campaign ${stamp}`);
    await dialog.getByLabel("Type").selectOption("human_assisted");
    await dialog.getByLabel("Objective").fill("Invite leads to a product demo");
    await dialog.getByRole("button", { name: "Create" }).click();
    await expect(page).toHaveURL(/\/campaigns\/[0-9a-f-]{36}$/);

    await page.getByLabel("Primary goal").fill("Book a demo");
    await page.getByRole("button", { name: "Save changes" }).click();
    await expect(page.getByText("Unsaved changes", { exact: true })).toBeHidden();

    // Attempt policy knobs are real controls stored in the configuration.
    await page.getByRole("tab", { name: "5 · Attempts & rules" }).click();
    const attempts = page.getByRole("slider", { name: "Max attempts" });
    await attempts.focus();
    await page.keyboard.press("ArrowDown");
    await expect(attempts).toHaveAttribute("aria-valuenow", "2");
    await page.getByRole("button", { name: "Save changes" }).click();
    await expect(page.getByText("Unsaved changes", { exact: true })).toBeHidden();

    await page.getByRole("tab", { name: "3 · Audience" }).click();
    await page.getByLabel("Source").selectOption("crm_filter");
    await page.getByRole("button", { name: "Create snapshot" }).click();
    await expect(page.getByRole("region", { name: /Audience snapshot v1/ })).toBeVisible();

    await page.getByRole("button", { name: "Validate" }).click();
    await page.getByRole("tab", { name: "6 · Review & approval" }).click();
    const checks = page.getByRole("list", { name: "Readiness checks" });
    await expect(checks.getByText("No eligible contacts in the audience snapshot.")).toBeVisible();
    await expect(page.getByText("needs changes", { exact: true }).first()).toBeVisible();

    await page.getByRole("tab", { name: "7 · Monitor" }).click();
    await expect(page.getByRole("link", { name: /Open execution console/ })).toBeVisible();

    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
    await page.evaluate(() => window.scrollTo(0, 0));
    const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(axe.violations).toEqual([]);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/campaign.png`, fullPage: true });

    await page.goto("/campaigns?tab=settings");
    await expect(page.getByText(/Platform limit: 08:00–21:00/)).toBeVisible();
  });
});
