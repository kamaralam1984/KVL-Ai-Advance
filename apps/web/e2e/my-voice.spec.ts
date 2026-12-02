import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const SHOTS = process.env.SCREENSHOT_DIR;

// Chromium's fake microphone plays a periodic tone: a real signal the browser records
// losslessly, resamples to 22.05 kHz WAV and uploads; the server measures its quality.
test.use({
  launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] },
  permissions: ["microphone"],
});

test.describe("My voice (own-voice recording studio)", () => {
  test("consent first, then record a line and get a measured quality report", async ({
    page,
    browserName,
  }) => {
    test.skip(browserName !== "chromium", "fake media devices are Chromium-only");
    test.setTimeout(120_000);
    const stamp = `${Date.now()}${Math.floor(Math.random() * 1000)}`;
    await page.goto("/voice-studio?tab=my-voice");
    await page.getByRole("button", { name: "New voice project" }).click();
    const dialog = page.getByRole("dialog", { name: "New voice project" });
    await dialog.getByLabel("Project name").fill(`E2E voice ${stamp}`);
    await dialog.getByRole("button", { name: "Create" }).click();
    await expect(page).toHaveURL(/\/voice-studio\/my-voice\/[0-9a-f-]{36}$/);

    // Step 1: consent (live statement with a one-time code + attestation).
    const consent = page.getByRole("region", { name: "Consent" });
    await consent.getByLabel("Your full name").fill("E2E Speaker");
    await consent.getByRole("button", { name: "Show my consent statement" }).click();
    await expect(consent.getByText(/पुष्टि कोड है \d \d \d \d \d \d/)).toBeVisible();
    // The consent screen must be readable (it was not: dark checkbox text on the dark device).
    const consentAxe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(consentAxe.violations).toEqual([]);
    await consent.getByRole("button", { name: "Open microphone" }).click();
    await expect(consent.getByRole("meter", { name: "Input" })).not.toHaveAttribute(
      "aria-valuetext",
      "No signal",
    );
    await consent.getByRole("button", { name: "Record consent" }).click();
    await page.waitForTimeout(5500);
    await consent.getByRole("button", { name: /^Stop/ }).click();
    await expect(consent.getByLabel("Play your consent recording")).toBeVisible();
    for (const cb of await consent.getByRole("checkbox").all()) await cb.check();
    await consent.getByRole("button", { name: "Save consent and continue" }).click();

    // Step 2: record one script line; the server measures it.
    const studio = page.getByRole("region", { name: "Recording studio" });
    await expect(studio).toBeVisible({ timeout: 20_000 });
    await expect(studio.getByText("नमस्ते, मैं आपकी सहायक बोल रही हूँ।")).toBeVisible();
    await studio.getByRole("button", { name: "Open microphone" }).click();
    await studio.getByRole("button", { name: "Record", exact: true }).click();
    await page.waitForTimeout(3500);
    await studio.getByRole("button", { name: /^Stop/ }).click();
    await expect(studio.getByLabel("Play this take")).toBeVisible();
    await studio.getByRole("button", { name: "Save take" }).click();
    await expect(studio.getByText("SNR", { exact: true })).toBeVisible({ timeout: 20_000 });
    await expect(studio.getByRole("status").filter({ hasText: /pass|warn|fail/ })).toBeVisible();
    await expect(page.getByRole("meter", { name: "Toward training minimum" })).toHaveAttribute(
      "aria-valuetext",
      /\d+ \/ 120/,
    );
    await expect(page.getByRole("button", { name: "Download training dataset" })).toBeDisabled();

    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
    const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(axe.violations).toEqual([]);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/my-voice.png`, fullPage: true });

    // Step 3: the training kit is served, and a large upload reaches the API (not cut
    // at the proxy); a file that is not this project's trained model is refused.
    expect((await page.request.get("/training/kvl_piper_train.ipynb")).status()).toBe(200);
    await page.getByLabel("Trained voice model (.zip)").setInputFiles({
      name: "kvl-voice-model-fake.zip",
      mimeType: "application/zip",
      buffer: Buffer.alloc(20 * 1024 * 1024, 7),
    });
    await page.getByRole("button", { name: "Install my voice" }).click();
    await expect(page.getByText("The file is not a valid KVL voice model zip.")).toBeVisible({
      timeout: 60_000,
    });

    // Revoke deletes the recordings.
    await page.getByRole("button", { name: "Revoke & delete recordings" }).click();
    await page
      .getByRole("dialog", { name: "Revoke this voice?" })
      .getByRole("button", { name: "Revoke" })
      .click();
    await expect(page.getByText("This voice project was revoked")).toBeVisible();
  });
});
