import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const SHOTS = process.env.SCREENSHOT_DIR;

// Real API + database + the self-hosted kvl-tts service. The E2E stack has no
// ELEVENLABS_API_KEY, so the studio must say so (no invented voices, samples or previews),
// a profile without a voice is blocked, and KVL Local voices preview for free.

test.describe("Voice Studio", () => {
  test("no-key catalog, profile builder controls, validation blocks, agent voice tab", async ({
    page,
  }) => {
    test.setTimeout(90_000);
    const stamp = `${Date.now()}${Math.floor(Math.random() * 1000)}`;
    await page.goto("/voice-studio");
    await expect(page.getByRole("heading", { name: "Voice Studio", level: 1 })).toBeVisible();
    await expect(page.getByText("Not set", { exact: true })).toBeVisible(); // provider key
    await expect(page.getByText("Not verified").first()).toBeVisible();

    await page.getByRole("tab", { name: "Voice catalog" }).click();
    await expect(
      page.getByText(/ELEVENLABS_API_KEY is not set on the server. Its voices are not listed./),
    ).toBeVisible();
    await expect(page.getByText(/own recordings with recorded consent/)).toBeVisible();

    await page.getByRole("tab", { name: "Voice profiles" }).click();
    await page.getByRole("button", { name: "New profile" }).click();
    const dialog = page.getByRole("dialog", { name: "New voice profile" });
    await dialog.getByLabel("Profile name").fill(`E2E voice ${stamp}`);
    await dialog.getByRole("button", { name: "Create" }).click();
    await expect(page).toHaveURL(/\/voice-studio\/profiles\/[0-9a-f-]{36}$/);

    // Capability-driven controls: four provider knobs + server volume, never pitch.
    const device = page.getByRole("region", { name: "Voice controls" });
    for (const name of ["Speed", "Stability", "Similarity", "Style", "Volume"]) {
      await expect(device.getByRole("slider", { name })).toBeVisible();
    }
    await expect(device.getByRole("slider", { name: /pitch/i })).toHaveCount(0);
    const speed = device.getByRole("slider", { name: "Speed" });
    await speed.focus();
    await page.keyboard.press("ArrowUp");
    await expect(speed).toHaveAttribute("aria-valuenow", "1.01");
    await expect(page.getByText(/Compatible with phone calls/)).toBeVisible();
    await expect(page.getByRole("button", { name: "Generate & play" })).toBeDisabled();

    await page.getByRole("button", { name: "Validate" }).click(); // saves first
    const checks = page.getByRole("list", { name: "Validation checks" });
    await expect(checks.getByText("Choose a voice from the catalog.")).toBeVisible();
    await expect(checks.getByText(/ELEVENLABS_API_KEY is not set/)).toBeVisible();
    await expect(page.getByRole("button", { name: "Publish" })).toBeDisabled();
    await expect(page.getByText("Unsaved changes", { exact: true })).toBeHidden();

    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
    await page.evaluate(() => window.scrollTo(0, 0));
    const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(axe.violations).toEqual([]);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/voice-studio.png`, fullPage: true });

    // Agent builder offers only published profiles (none yet) and explains the fallback rule.
    await page.goto("/agents");
    await page.getByRole("button", { name: "New agent" }).click();
    const create = page.getByRole("dialog", { name: "New agent" });
    await create.getByLabel("Name (internal)").fill(`E2E voice agent ${stamp}`);
    await create.getByRole("button", { name: "Create" }).click();
    await expect(page).toHaveURL(/\/agents\/[0-9a-f-]{36}$/);
    await page.getByRole("tab", { name: "Voice" }).click();
    await expect(page.getByLabel("Voice profile (published)")).toHaveValue("");
    await expect(page.getByText(/no fallback voice/)).toBeVisible();
  });
});

test.describe("Self-hosted voices (KVL Local)", () => {
  test("choose a free local voice and hear a real telephone preview", async ({ page }) => {
    test.setTimeout(90_000);
    const stamp = `${Date.now()}${Math.floor(Math.random() * 1000)}`;
    await page.goto("/voice-studio?tab=catalog");
    await expect(page.getByText("Rohan (Hindi)").first()).toBeVisible({ timeout: 20_000 });
    await expect(page.getByText("Evaluation only").first()).toBeVisible();

    await page.goto("/voice-studio?tab=profiles");
    await page.getByRole("button", { name: "New profile" }).click();
    const dialog = page.getByRole("dialog", { name: "New voice profile" });
    await dialog.getByLabel("Profile name").fill(`E2E local voice ${stamp}`);
    await dialog.getByRole("button", { name: "Create" }).click();
    await expect(page).toHaveURL(/\/voice-studio\/profiles\/[0-9a-f-]{36}$/);

    await page.getByLabel("Voice engine").selectOption("kvl_local");
    await page.getByLabel("Voice (provider catalog)").selectOption("piperhirohan");
    await expect(page.getByText(/Evaluation only — /)).toBeVisible();
    await expect(page.getByText("ELEVENLABS_API_KEY is not set on the server.")).toHaveCount(0);
    const device = page.getByRole("region", { name: "Voice controls" });
    await expect(device.getByRole("slider", { name: "Steadiness" })).toBeVisible();
    await expect(device.getByRole("slider", { name: "Similarity" })).toHaveCount(0);

    const preview = page.waitForResponse(
      (r) => r.url().includes("/voice-studio/preview") && r.request().method() === "POST",
    );
    await page.getByRole("button", { name: "Generate & play" }).click();
    const res = await preview;
    expect(res.status()).toBe(200);
    expect(res.headers()["content-type"]).toBe("audio/wav");
    expect((await res.body()).byteLength).toBeGreaterThan(8000); // > 0.5 s of 8 kHz audio
    await expect(page.getByText("The browser could not play this audio.")).toHaveCount(0);

    await page.getByRole("button", { name: "Validate" }).click();
    const checks = page.getByRole("list", { name: "Validation checks" });
    await expect(checks.getByText(/Evaluation-only voice/)).toBeVisible();
    await expect(checks.getByText(/ELEVENLABS_API_KEY/)).toHaveCount(0);
    const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(axe.violations).toEqual([]);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/voice-local.png`, fullPage: true });
  });
});
