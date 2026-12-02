import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const SHOTS = process.env.SCREENSHOT_DIR;

// Real API + database + worker. The E2E stack has no AI key and no analysed calls: the
// overview must show real zeros with definitions, the engine must say the key is
// missing (never pretend), and the starter taxonomy/scorecard must be editable.

test.describe("Call intelligence", () => {
  test("overview, honest engine state, categories and scorecards", async ({ page }) => {
    test.setTimeout(90_000);
    await page.goto("/intelligence");
    await expect(page.getByRole("heading", { name: "Call intelligence", level: 1 })).toBeVisible();
    const dev = page.getByRole("region", { name: "Processing" });
    await expect(dev).toBeVisible();
    await expect(page.getByText(/How these numbers are calculated/)).toBeVisible();
    await page.evaluate(() => window.scrollTo(0, 0));
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
    expect(
      (await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze()).violations,
    ).toEqual([]);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/intelligence.png`, fullPage: true });

    await page.getByRole("tab", { name: "Settings" }).click();
    const engine = page.getByRole("region", { name: "Intelligence engine" });
    await expect(engine.getByText(/ANTHROPIC_API_KEY is not set/)).toBeVisible();
    await expect(page.getByRole("button", { name: "Save settings" })).toBeDisabled();

    await page.getByRole("tab", { name: "Categories" }).click();
    await expect(page.getByText("Pricing", { exact: true })).toBeVisible();
    const stamp = `${Date.now()}`.slice(-6);
    await page.getByLabel("Code").fill(`warranty_${stamp}`);
    await page.getByRole("textbox", { name: "Label" }).fill(`Warranty ${stamp}`);
    await page.getByLabel("Keywords (comma separated)").fill("warranty, guarantee");
    await page.getByRole("button", { name: "Add category" }).click();
    await expect(page.getByText("Category added.")).toBeVisible();
    await expect(page.getByText(`Warranty ${stamp}`)).toBeVisible();

    await page.getByRole("tab", { name: "Scorecards" }).click();
    await expect(page.getByText(/Standard call quality · v/)).toBeVisible();
    await page.getByRole("tab", { name: "Calls" }).click();
    await expect(page.getByRole("heading", { name: /^Calls \(\d+\)$/ })).toBeVisible();
    await page.evaluate(() => window.scrollTo(0, 0));
    expect(
      (await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze()).violations,
    ).toEqual([]);
  });

  test("search needs two characters and searches redacted text", async ({ page }) => {
    await page.goto("/intelligence");
    await page.getByRole("tab", { name: "Search" }).click();
    await expect(page.getByRole("button", { name: "Search" })).toBeDisabled();
    await page.getByLabel("Search transcripts and summaries").fill("price");
    await page.getByRole("button", { name: "Search" }).click();
    await expect(page.getByText(/Searches redacted text only/)).toBeVisible();
  });
});
