import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const SHOTS = process.env.SCREENSHOT_DIR;

// Real API + database + worker. The E2E stack has no telephony provider: the workspace
// must say calls cannot reach the agent, presence must round-trip through the API, and
// the supervisor view must show the agent's real status — never invented calls.

test.describe("Call center", () => {
  test("agent presence is real and the floor view reflects it", async ({ page }) => {
    test.setTimeout(90_000);
    await page.goto("/call-center");
    await expect(page.getByRole("heading", { name: "Call center", level: 1 })).toBeVisible();
    const agent = page.getByRole("region", { name: "Agent console" });
    await expect(agent).toBeVisible();
    // Truthful channel line: either no phone yet, or the phone/browser set in the dialer.
    await expect(
      agent.getByText(
        /No phone set: queue calls cannot reach you|Calls ring (your phone|in this browser)/,
      ),
    ).toBeVisible();

    await agent.getByRole("button", { name: "On break" }).click();
    await expect(agent.getByRole("button", { name: "On break" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    await agent.getByRole("button", { name: "Available" }).click();
    await expect(agent.getByRole("button", { name: "Available" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    await expect(page.getByText("No active call")).toBeVisible();

    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
    await page.evaluate(() => window.scrollTo(0, 0));
    const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(axe.violations).toEqual([]);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/call-center.png`, fullPage: true });

    await page.getByRole("tab", { name: "Supervisor" }).click();
    const floor = page.getByRole("region", { name: "Floor status" });
    await expect(floor).toBeVisible();
    await expect(floor.getByRole("meter", { name: "Agents busy" })).toBeVisible();
    await expect(page.getByText(/Listening in, whisper and barge are not available/)).toBeVisible();
    await page.evaluate(() => window.scrollTo(0, 0));
    const axe2 = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(axe2.violations).toEqual([]);
  });

  test("setup: team, queue and seeded outcomes", async ({ page }) => {
    test.setTimeout(90_000);
    const stamp = `${Date.now()}${Math.floor(Math.random() * 1000)}`;
    await page.goto("/call-center");
    await page.getByRole("tab", { name: "Setup" }).click();
    await expect(page.getByRole("region", { name: "Call handling" })).toBeVisible();
    await expect(page.getByRole("slider", { name: "Wrap-up time" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Save settings" })).toBeDisabled();
    // Recording needs a disclosure callers hear first: the server refuses without one.
    await page.getByRole("switch", { name: "Record every queue call" }).click();
    await page.getByRole("button", { name: "Save settings" }).click();
    await expect(page.getByText(/needs a disclosure that callers hear first/)).toBeVisible();
    await page.getByRole("button", { name: "Discard" }).click();

    await page.getByLabel("New team").fill(`Desk ${stamp}`);
    await page.getByRole("button", { name: "Create team" }).click();
    await expect(page.getByText("Team created.")).toBeVisible();

    await page.getByRole("button", { name: "New queue" }).click();
    const dialog = page.getByRole("dialog", { name: "New queue" });
    await dialog.getByLabel("Name").fill(`Sales ${stamp}`);
    await dialog.getByLabel("Team").selectOption({ label: `Desk ${stamp}` });
    await expect(dialog.getByText(/No active numbers/)).toBeVisible();
    await dialog.getByRole("button", { name: "Save queue" }).click();
    await expect(page.getByText(/Queue saved/)).toBeVisible();
    await expect(page.getByRole("cell", { name: `Sales ${stamp}` })).toBeVisible();
    await expect(page.getByRole("cell", { name: "Do not call me again" })).toBeVisible();
    await page.evaluate(() => window.scrollTo(0, 0));
    const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(axe.violations).toEqual([]);
  });
});
