import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

// Phase 20 — real API: workspace privacy controls and the two-step sign-in panel.
// (Platform tools need a platform role, which the E2E account does not have.)

test.describe("Security & privacy", () => {
  test("privacy tab, retention save and account two-step panel", async ({ page }) => {
    test.setTimeout(60_000);
    await page.goto("/workspace/settings?tab=privacy");
    await expect(page.getByRole("region", { name: "Retention & legal hold" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Place legal hold" })).toBeDisabled();
    await page.getByLabel("Transcripts (days)").fill("365");
    await page.getByRole("button", { name: "Save retention" }).click();
    await expect(page.getByText("Retention saved.")).toBeVisible();
    await page.evaluate(() => window.scrollTo(0, 0));
    expect(
      (await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze()).violations,
    ).toEqual([]);

    await page.goto("/account/security");
    await expect(page.getByRole("heading", { name: "Two-step sign-in" })).toBeVisible();
    await page.evaluate(() => window.scrollTo(0, 0));
    expect(
      (await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze()).violations,
    ).toEqual([]);

    // Platform console is refused for workspace users (server-side), with an honest message.
    await page.goto("/operations");
    await expect(page.getByText("No access to the operations console")).toBeVisible();
  });
});
