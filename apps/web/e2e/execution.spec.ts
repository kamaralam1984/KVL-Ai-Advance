import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const SHOTS = process.env.SCREENSHOT_DIR;

// Real API + database + worker. The E2E stack has no telephony provider and no voice
// engine keys, and its leads have no recorded consent: the dry run must report exactly
// those blockers, place no call, and the console must never invent live numbers.

test.describe("Auto dialer (campaign execution)", () => {
  test("dry run reports real blockers and places no call", async ({ page }) => {
    test.setTimeout(90_000);
    const stamp = `${Date.now()}${Math.floor(Math.random() * 1000)}`;
    await page.goto("/campaigns?tab=list");
    await page.getByRole("button", { name: "New campaign" }).click();
    const dialog = page.getByRole("dialog", { name: "New campaign" });
    await dialog.getByLabel("Campaign name").fill(`E2E dialer ${stamp}`);
    await dialog.getByLabel("Type").selectOption("ai_outbound");
    await dialog.getByLabel("Objective").fill("Invite leads to a product demo");
    await dialog.getByRole("button", { name: "Create" }).click();
    await expect(page).toHaveURL(/\/campaigns\/[0-9a-f-]{36}$/);
    const id = page.url().split("/").pop()!;

    await page.getByRole("tab", { name: "7 · Monitor" }).click();
    await page.getByRole("link", { name: /Open execution console/ }).click();
    await expect(page).toHaveURL(new RegExp(`/campaigns/${id}/execution$`));
    await expect(page.getByRole("heading", { name: "Campaign execution", level: 1 })).toBeVisible();
    await expect(page.getByText(/Only approved campaigns can be executed/)).toBeVisible();
    await expect(page.getByText("This campaign has not been executed yet.")).toBeVisible();
    await expect(page.getByRole("button", { name: "5 · Start…" })).toBeDisabled();

    await page.getByRole("button", { name: "4 · Dry run (no calls)" }).click();
    const checks = page.getByRole("list", { name: "Execution checks" });
    await expect(checks.getByText(/The campaign must be approved/)).toBeVisible();
    await expect(checks.getByText("Choose a telephony provider route.")).toBeVisible();
    await expect(checks.getByText(/AI voice engine:/)).toBeVisible();
    await expect(page.getByText(/0 calls placed/)).toBeVisible();
    await expect(page.getByText(/No duration or cost estimate/)).toBeVisible();
    await expect(page.getByRole("button", { name: "5 · Start…" })).toBeDisabled();
    await expect(page.getByRole("status").filter({ hasText: /Last updated/ })).toBeVisible();

    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
    await page.evaluate(() => window.scrollTo(0, 0));
    const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(axe.violations).toEqual([]);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/execution.png`, fullPage: true });
  });

  test("dialing limits are real knobs; emergency stop needs a reason", async ({ page }, info) => {
    await page.goto("/campaigns?tab=dialing");
    const knob = page.getByRole("slider", { name: "Dispatch / min" });
    await expect(knob).toBeVisible();
    await expect(page.getByRole("button", { name: "Save limits" })).toBeDisabled(); // no changes yet
    await page.getByRole("button", { name: "Stop all dialing" }).click();
    const dialog = page.getByRole("dialog", { name: "Stop all dialing in this workspace?" });
    await expect(dialog.getByRole("button", { name: "Stop all dialing" })).toBeDisabled();
    await dialog.getByRole("button", { name: "Back" }).click();
    // Saving changes the shared workspace: one viewport does it (optimistic versioning).
    if (info.project.name !== "desktop") return;
    const before = Number(await knob.getAttribute("aria-valuenow"));
    await knob.focus();
    await page.keyboard.press(before >= 60 ? "ArrowDown" : "ArrowUp");
    await page.getByRole("button", { name: "Save limits" }).click();
    await expect(page.getByText(/Limits saved/)).toBeVisible();
    await page.reload();
    await expect(page.getByRole("slider", { name: "Dispatch / min" })).toHaveAttribute(
      "aria-valuenow",
      String(before >= 60 ? before - 1 : before + 1),
    );
    const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(axe.violations).toEqual([]);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/dialing-limits.png`, fullPage: true });
  });
});
