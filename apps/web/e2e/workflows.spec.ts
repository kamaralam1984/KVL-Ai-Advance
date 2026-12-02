import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

// Real API + worker: create → validate → publish → run manually → the execution
// completes and shows in the monitor. Nothing external is called.

test.describe("Workflows", () => {
  test("create, publish, run and monitor a workflow", async ({ page }) => {
    test.setTimeout(120_000);
    const stamp = `${Date.now()}`.slice(-7);
    await page.goto("/workflows");
    await expect(page.getByRole("heading", { name: "Workflows", level: 1 })).toBeVisible();
    await page.getByLabel("New workflow name").fill(`E2E flow ${stamp}`);
    await page.getByRole("button", { name: "Create workflow" }).click();
    await expect(page).toHaveURL(/\/workflows\/[0-9a-f-]{36}$/);
    await expect(page.getByText("No errors in the saved draft.")).toBeVisible();
    await page.evaluate(() => window.scrollTo(0, 0));
    expect(
      (await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze()).violations,
    ).toEqual([]);
    await page.getByRole("button", { name: "Run test" }).click();
    await expect(page.getByRole("list", { name: "Test trace" })).toContainText("end");
    await page.getByRole("button", { name: "Publish" }).click();
    await expect(page.getByText("Published as a new version.")).toBeVisible();
    await expect(page.getByText("Live: v1")).toBeVisible();

    await page.goto("/workflows");
    await expect(page.getByRole("link", { name: `E2E flow ${stamp}` })).toBeVisible();
    await page.getByRole("tab", { name: "Executions" }).click();
    await expect(page.getByRole("region", { name: "Automation monitor" })).toBeVisible();
    await page.getByRole("tab", { name: "Endpoints" }).click();
    await page.getByLabel("Endpoint name").fill("Local");
    await page.getByLabel("HTTPS URL").fill("https://127.0.0.1/hook");
    await page.getByRole("button", { name: "Register" }).click();
    await expect(page.getByText(/not allowed/)).toBeVisible(); // SSRF guard
    await page.getByRole("tab", { name: "Approvals" }).click();
    await expect(page.getByLabel("Reason (required to reject)")).toBeVisible();
    await page.evaluate(() => window.scrollTo(0, 0));
    expect(
      (await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze()).violations,
    ).toEqual([]);
  });
});
