import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const SHOTS = process.env.SCREENSHOT_DIR;

// Uses the shared signed-in owner + workspace from auth.setup.ts. The local stack has no
// provider keys, so the engine must say so and refuse AI calls, never fake a session.

test.describe("AI Call Machine", () => {
  test("shows truthful engine readiness, empty sessions and blocks AI calls", async ({ page }) => {
    await page.goto("/voice");
    await expect(page.getByRole("heading", { name: "AI Call Machine", level: 1 })).toBeVisible();
    await expect(page.getByText(/DEEPGRAM_API_KEY is not set on the server/)).toBeVisible();
    await expect(page.getByText("Not configured").first()).toBeVisible();
    const call = page.getByRole("button", { name: /AI test call/ });
    await expect(call).toBeDisabled();
    await expect(page.getByText("No AI calls yet")).toBeVisible();
    await expect(page.getByText("No AI sessions in this window")).toBeVisible();

    const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(axe.violations).toEqual([]);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/voice.png`, fullPage: true });
  });
});
