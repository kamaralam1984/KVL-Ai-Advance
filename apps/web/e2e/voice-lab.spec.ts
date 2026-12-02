import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const SHOTS = process.env.SCREENSHOT_DIR;

// Chromium's fake microphone plays a periodic beep, which gives a real signal to measure.
test.use({
  launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] },
  permissions: ["microphone"],
});

test.describe("Voice Lab device", () => {
  test("measures the live mic, and the pitch knob really shifts the output", async ({
    page,
    browserName,
  }) => {
    test.skip(browserName !== "chromium", "fake media devices are Chromium-only");
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("console", (m) => m.type() === "error" && errors.push(m.text()));

    await page.goto("/voice");
    await page.getByRole("link", { name: "Open Voice Lab" }).click();
    await expect(page.getByRole("heading", { name: "Voice Lab", level: 1 })).toBeVisible();
    const device = page.getByRole("region", { name: "Voice Lab" });
    await expect(device.getByText("Mic off")).toBeVisible();
    await expect(device.getByRole("meter", { name: "Input level" })).toHaveAttribute(
      "aria-valuetext",
      "No signal",
    );

    await device.getByRole("button", { name: "Start microphone" }).click();
    await expect(device.getByText("Mic live")).toBeVisible();
    // A measured pitch from the real (fake-device) signal appears.
    await expect(device.getByText("Input pitch", { exact: true }).locator("..")).toContainText(
      /\d+\s*Hz/,
      {
        timeout: 15_000,
      },
    );

    // The light equalizer is lit from the measured output spectrum (not animated).
    await expect(device.getByRole("img", { name: /^Output equalizer: \d/ })).toBeVisible();

    const knob = device.getByRole("slider", { name: "Pitch" });
    await knob.focus();
    for (let i = 0; i < 5; i++) await knob.press("ArrowUp");
    await expect(knob).toHaveAttribute("aria-valuetext", "+5 st");

    // Measured on the real signal: output pitch ≈ input × 2^(5/12) ≈ 1.335.
    const hz = async (label: string) => {
      const t = await device.getByText(label, { exact: true }).locator("..").innerText();
      const m = /(\d+)\s*Hz/.exec(t);
      return m ? Number(m[1]) : null;
    };
    await expect
      .poll(
        async () => {
          const [i, o] = [await hz("Input pitch"), await hz("Output pitch")];
          return i && o ? Math.abs(o / i - 1.335) < 0.07 : false;
        },
        { timeout: 20_000, intervals: [50] },
      )
      .toBe(true);

    // Template + auto-tune: real correction measured from the live signal.
    await device.getByLabel("Template", { exact: true }).selectOption("hard-tune");
    await expect(device.getByRole("button", { name: "Auto-tune on" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    await expect(device.getByText("Correction", { exact: true }).locator("..")).toContainText(
      /-?\d+\s*cents/,
      {
        timeout: 15_000,
      },
    );

    // Recording: a real take of the processed voice, playable and downloadable in-browser.
    await device.getByRole("button", { name: "Record" }).click();
    await expect(device.getByRole("timer", { name: "Recording time" })).toContainText("0:01", {
      timeout: 10_000,
    });
    await device.getByRole("button", { name: "Stop recording" }).click();
    const takes = device.getByRole("list", { name: "Recordings" });
    await expect(takes.getByText("Take 1")).toBeVisible();
    await expect(takes.getByRole("link", { name: "Download" })).toHaveAttribute("href", /^blob:/);

    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
    const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(axe.violations).toEqual([]);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/voice-lab.png`, fullPage: true });

    await device.getByRole("button", { name: "Stop microphone" }).click();
    await expect(device.getByText("Mic off")).toBeVisible();
    expect(errors.filter((e) => /Content Security Policy|AudioWorklet|addModule/i.test(e))).toEqual(
      [],
    );
  });
});
