import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const SHOTS = process.env.SCREENSHOT_DIR;

// Real API + database. No ANTHROPIC_API_KEY in the E2E stack, so the preview must say it
// is showing the assembled configuration only (never a fake reply).

test.describe("AI agent builder", () => {
  test("create, block on validation, fix, publish, preview, diff", async ({ page }) => {
    test.setTimeout(90_000);
    const stamp = `${Date.now()}${Math.floor(Math.random() * 1000)}`;
    await page.goto("/agents");
    await expect(page.getByRole("heading", { name: "AI Agents", level: 1 })).toBeVisible();

    await page.getByRole("button", { name: "New agent" }).click();
    const create = page.getByRole("dialog", { name: "New agent" });
    await create.getByLabel("Name (internal)").fill(`E2E agent ${stamp}`);
    await create.getByRole("button", { name: "Create" }).click();
    await expect(page).toHaveURL(/\/agents\/[0-9a-f-]{36}$/);
    await expect(page.getByRole("heading", { name: "Agent builder", level: 1 })).toBeVisible();

    // Empty defaults are blocked: no name, objective or disclosure.
    await page.getByRole("button", { name: "Validate" }).click();
    const checks = page.getByRole("list", { name: "Validation checks" });
    await expect(checks.getByText("An AI disclosure is required", { exact: false })).toBeVisible();
    await expect(page.getByRole("button", { name: "Publish" })).toBeDisabled();

    await page.getByLabel("Name callers hear").fill("Asha");
    await page.getByLabel("Business / brand").fill("Acme Water");
    await page.getByLabel("Objective").fill("Invite the caller to book a free demo.");
    await page
      .getByLabel(/AI disclosure/)
      .fill("Namaste, main Acme Water ki AI assistant hoon. Aap ek AI se baat kar rahe hain.");
    await expect(page.getByText("Unsaved changes")).toBeVisible();
    await page.getByRole("button", { name: "Save draft" }).click();
    await expect(page.getByText("Unsaved changes")).toBeHidden();
    await page.getByRole("button", { name: "Validate" }).click();
    await expect(checks.getByText("An AI disclosure is required", { exact: false })).toBeHidden();

    await page.getByRole("button", { name: "Publish" }).click();
    const publish = page.getByRole("dialog", { name: /Publish/ });
    const ack = publish.getByLabel("I reviewed these warnings");
    if (await ack.isVisible()) await ack.check();
    await publish.getByRole("button", { name: "Publish" }).click();
    await expect(publish).toBeHidden();
    await expect(page.getByText("Live v1")).toBeVisible();
    await expect(page.getByRole("list", { name: "Versions" }).getByText("Live")).toBeVisible();

    await page.getByLabel("Sample caller message").fill("Demo kab ho sakta hai?");
    await page.getByRole("button", { name: "Preview reply" }).click();
    await expect(page.getByText(/ANTHROPIC_API_KEY is not set/)).toBeVisible();
    await page.getByLabel("Show the assembled system prompt").check();
    await expect(page.getByText(/Acme Water/).last()).toBeVisible();

    // Edit after publishing: the live version is untouched; the diff shows the change.
    await page.getByLabel("Name callers hear").fill("Asha Rao");
    await page.getByRole("button", { name: "Save draft" }).click();
    await expect(page.getByText("Unsaved changes")).toBeHidden();
    await page.getByRole("button", { name: "Diff vs draft" }).click();
    await expect(page.getByRole("list", { name: "Differences" })).toContainText(
      "identity.agent_name",
    );

    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0); // no horizontal page scroll at any viewport
    await page.evaluate(() => window.scrollTo(0, 0)); // sticky header over content skews contrast
    const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(axe.violations).toEqual([]);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/agents.png`, fullPage: true });

    await page.goto("/agents");
    const row = page.getByRole("row", { name: new RegExp(`E2E agent ${stamp}`) });
    await expect(row.getByText("published", { exact: true })).toBeVisible(); // version column is hidden on phones
  });
});
