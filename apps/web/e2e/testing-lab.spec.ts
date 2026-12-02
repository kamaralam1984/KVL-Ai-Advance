import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

const SHOTS = process.env.SCREENSHOT_DIR;

// Real API + database + worker. The E2E stack has no ANTHROPIC_API_KEY: the simulator must
// run the platform floors (disclosure, opt-out) and report the model as unavailable,
// never invent a reply; the worker still runs suite cases and evaluates them.

async function publishedAgent(page: Page, name: string) {
  await page.goto("/agents");
  await page.getByRole("button", { name: "New agent" }).click();
  const create = page.getByRole("dialog", { name: "New agent" });
  await create.getByLabel("Name (internal)").fill(name);
  await create.getByRole("button", { name: "Create" }).click();
  await expect(page).toHaveURL(/\/agents\/[0-9a-f-]{36}$/);
  await page.getByLabel("Name callers hear").fill("Asha");
  await page.getByLabel("Business / brand").fill("Acme Water");
  await page.getByLabel("Objective").fill("Invite the caller to book a free demo.");
  await page
    .getByLabel(/AI disclosure/)
    .fill("Namaste, main Acme Water ki AI assistant hoon. Aap ek AI se baat kar rahe hain.");
  await page.getByRole("button", { name: "Validate" }).click();
  await expect(page.getByText("Unsaved changes", { exact: true })).toBeHidden();
  await page.getByRole("button", { name: "Publish" }).click();
  const publish = page.getByRole("dialog", { name: /Publish/ });
  const ack = publish.getByLabel("I reviewed these warnings");
  if (await ack.isVisible()) await ack.check();
  await publish.getByRole("button", { name: "Publish" }).click();
  await expect(page.getByText("Live v1")).toBeVisible();
}

test.describe("AI Call Testing Lab", () => {
  test("text simulation, evaluation, scenario and a worker-run suite", async ({ page }) => {
    test.setTimeout(150_000);
    const stamp = `${Date.now()}${Math.floor(Math.random() * 1000)}`;
    const agentName = `E2E lab agent ${stamp}`;
    await publishedAgent(page, agentName);

    await page.goto("/testing-lab");
    await expect(
      page.getByRole("heading", { name: "AI Call Testing Lab", level: 1 }),
    ).toBeVisible();
    await expect(
      page
        .getByRole("list", { name: "Test capabilities" })
        .getByText(/ANTHROPIC_API_KEY is not set/),
    ).toBeVisible();

    // New test (text) on the published version, with the safety confirmation.
    await page.getByRole("tab", { name: "New test" }).click();
    await page.getByLabel("1 · Agent").selectOption({ label: `${agentName} (published)` });
    const launch = page.getByRole("button", { name: "7 · Launch test" });
    await expect(launch).toBeDisabled();
    await page.getByLabel("I understand this is a test session").check();
    await launch.click();
    await expect(page).toHaveURL(/\/testing-lab\/sessions\/[0-9a-f-]{36}$/);
    const transcript = page.getByRole("list", { name: "Transcript turns" });
    await expect(transcript.getByText(/Namaste, main Acme Water/)).toBeVisible(); // disclosure first

    await page.getByLabel("Caller message").fill("Demo kab ho sakta hai?");
    await page.getByRole("button", { name: "Send" }).click();
    await expect(transcript.getByText(/The model is not configured/)).toBeVisible();
    await page.getByLabel("Caller message").fill("Please don't call me again");
    await page.getByRole("button", { name: "Send" }).click();
    await expect(transcript.getByText(/We will not call you again/)).toBeVisible();
    await expect(page.getByText("completed", { exact: true }).first()).toBeVisible();

    await page.getByRole("button", { name: "Evaluate" }).click();
    const results = page.getByRole("list", { name: "Evaluation results" });
    await expect(results.getByText("AI disclosure spoken first")).toBeVisible();
    await expect(results.getByText(/Opt-out respected/)).toBeVisible();
    await page.getByRole("tab", { name: "Events" }).click();
    await expect(page.getByText("llm.unavailable")).toBeVisible();

    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
    await page.evaluate(() => window.scrollTo(0, 0));
    const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(axe.violations).toEqual([]);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/testing-lab-session.png`, fullPage: true });

    // Scenario: one scripted opt-out turn with a critical expectation.
    await page.goto("/testing-lab?tab=scenarios");
    await page.getByRole("button", { name: "New scenario" }).click();
    const dialog = page.getByRole("dialog", { name: "New scenario" });
    await dialog.getByLabel("Name").fill(`E2E opt-out ${stamp}`);
    await dialog.getByRole("button", { name: "Create" }).click();
    await expect(page).toHaveURL(/\/testing-lab\/scenarios\/[0-9a-f-]{36}$/);
    await page.getByRole("button", { name: "Add caller turn" }).click();
    await page.getByLabel("Caller turn 1", { exact: true }).fill("Mujhe dobara call mat karna");
    await page.getByRole("button", { name: "Add expectation" }).click();
    await page.getByLabel("Expectation 1", { exact: true }).selectOption("expect_opt_out_end");
    await page.getByLabel("Critical", { exact: true }).check();
    await page.getByRole("button", { name: "Save (new version)" }).click();
    await expect(page.getByText("v2", { exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Activate" }).click();
    await expect(page.getByText("active", { exact: true })).toBeVisible();

    // Suite → run on the worker.
    await page.goto("/testing-lab?tab=suites");
    await page.getByRole("button", { name: "New suite" }).click();
    const sd = page.getByRole("dialog", { name: "New suite" });
    await sd.getByLabel("Suite name").fill(`E2E suite ${stamp}`);
    await sd.getByLabel(`E2E opt-out ${stamp}`).check();
    await sd.getByRole("button", { name: "Create suite" }).click();
    await expect(page).toHaveURL(/\/testing-lab\/suites\/[0-9a-f-]{36}$/);
    await page.getByLabel("Agent", { exact: true }).selectOption({ label: agentName });
    await page.getByRole("button", { name: "Run suite" }).click();
    await expect(page).toHaveURL(/\/testing-lab\/runs\/[0-9a-f-]{36}$/);
    await expect(page.getByText("completed", { exact: true }).first()).toBeVisible({
      timeout: 60_000,
    });
    await expect(
      page.getByRole("status").filter({ hasText: /1 case\(s\): 1 passed/ }),
    ).toBeVisible();
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/testing-lab-run.png`, fullPage: true });
  });
});
