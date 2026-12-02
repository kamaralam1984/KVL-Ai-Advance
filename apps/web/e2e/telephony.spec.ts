import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const SHOTS = process.env.SCREENSHOT_DIR;

// Uses the shared signed-in owner + workspace from auth.setup.ts. No real carrier credentials
// are used: the provider is saved with syntactically valid but fake credentials, so the live
// connection test must FAIL — proving nothing is ever marked connected without the carrier.

test.describe("Telephony", () => {
  test.beforeEach(() => {
    test.skip(test.info().project.name !== "desktop", "Telephony journey runs once, on desktop");
  });

  test("connect a provider safely; failed test blocks activation and calling", async ({ page }) => {
    test.setTimeout(120_000);
    const secret = "0123456789abcdef0123456789abcdef";

    await page.goto("/telephony");
    await expect(
      page
        .getByText("No telephony provider connected")
        .or(page.getByRole("list", { name: "Telephony providers" }))
        .first(),
    ).toBeVisible();
    const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(axe.violations).toEqual([]);

    // Setup wizard, steps 1–4: provider → environment → credentials → review & save.
    await page.goto("/telephony/providers/new");
    await expect(page.getByRole("list", { name: "Provider setup steps" })).toBeVisible();
    const cont = page.getByRole("button", { name: "Continue" });
    await cont.click();
    await page.getByRole("textbox", { name: "Display name" }).fill("E2E Twilio");
    await cont.click();
    const token = page.getByLabel("Auth Token");
    await expect(token).toHaveAttribute("type", "password");
    await page.getByRole("textbox", { name: "Account SID" }).fill(`AC${"0".repeat(32)}`);
    await token.fill(secret);
    await cont.click();
    await expect(page.getByText("•••• (hidden)")).toBeVisible();
    await expect(page.locator("body")).not.toContainText(secret);
    const wizardAxe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(wizardAxe.violations).toEqual([]);
    await page.getByRole("button", { name: "Save provider" }).click();

    await expect(page).toHaveURL(/\/telephony\/providers\/[0-9a-f-]+\?created=1$/);
    await expect(page.getByText(/not connected yet/)).toBeVisible();
    await expect(page.getByText("Not tested")).toBeVisible();
    await expect(page.getByText("••••cdef").first()).toBeVisible();
    await expect(page.locator("body")).not.toContainText(secret); // secret never rendered
    const activate = page.getByRole("button", { name: "Activate for calling" });
    await expect(activate).toBeDisabled();
    await expect(page.getByText("Not verified")).toBeVisible(); // capabilities not claimed yet
    await expect(
      page.getByRole("list", { name: "Provider audit history" }).getByText("Provider added"),
    ).toBeVisible();

    // Live test against the carrier with fake credentials → must fail, never "Connected".
    await page.getByRole("button", { name: "Test connection" }).click();
    await expect(page.getByText(/Connection failed|Disconnected/).first()).toBeVisible({
      timeout: 45_000,
    });
    await expect(page.getByText("Connected", { exact: true })).toHaveCount(0);
    await expect(activate).toBeDisabled();
    const detailAxe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(detailAxe.violations).toEqual([]);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/telephony-provider.png`, fullPage: true });
    const providerUrl = page.url().split("?")[0]!;

    // Calling is blocked with a reason while no provider is active.
    await page.goto("/telephony/calls");
    await expect(page.getByText("No calls yet")).toBeVisible();
    await page.getByRole("button", { name: "Place test call" }).click();
    const dialog = page.getByRole("dialog", { name: "Place a test call" });
    await expect(dialog.getByRole("status")).toContainText("No active provider");
    await expect(dialog.getByRole("button", { name: "Call now" })).toBeDisabled();
    await dialog.getByRole("button", { name: "Cancel" }).click();

    await page.goto("/telephony/numbers");
    await expect(page.getByText("No phone numbers yet")).toBeVisible();

    // Clean up: removal destroys the stored secret.
    await page.goto(providerUrl);
    await page.getByRole("button", { name: "Remove" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Remove provider" }).click();
    await expect(page).toHaveURL(/\/telephony$/);
  });
});
