import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const SHOTS = process.env.SCREENSHOT_DIR;

// Real pipeline: the kb-worker container processes the pasted text; no provider keys
// are configured, so search must say it is keyword-only and still find the passage.

test.describe("AI Brain (Knowledge)", () => {
  test("create a collection, add text, wait for processing, search it", async ({ page }) => {
    test.setTimeout(120_000);
    const stamp = `${Date.now()}${Math.floor(Math.random() * 1000)}`;
    const word = `zebrafilter${stamp}`;
    await page.goto("/knowledge");
    await expect(
      page.getByRole("heading", { name: "AI Brain (Knowledge)", level: 1 }),
    ).toBeVisible();
    await expect(page.getByText(/search is keyword-only/)).toBeVisible();

    await page.getByRole("button", { name: /New collection/ }).click();
    const create = page.getByRole("dialog", { name: "New collection" });
    await create.getByLabel("Name").fill(`E2E KB ${stamp}`);
    await create.getByRole("button", { name: "Create" }).click();
    await expect(create).toBeHidden();
    await page
      .getByRole("list", { name: "Collections" })
      .getByRole("link", { name: `E2E KB ${stamp}` })
      .click();

    await page.getByRole("button", { name: /Paste text/ }).click();
    const paste = page.getByRole("dialog", { name: "Paste text" });
    await paste.getByLabel("Title").fill("Filter FAQ");
    await paste.getByLabel("Text").fill(`Filters\n\nThe ${word} cartridge lasts six months.`);
    await paste.getByRole("button", { name: "Add" }).click();
    await expect(paste).toBeHidden();
    const row = page
      .getByRole("table", { name: "Documents" })
      .getByRole("row", { name: /Filter FAQ/ });
    await expect(row.getByText("Ready")).toBeVisible({ timeout: 60_000 }); // worker finished

    await page.goto("/knowledge");
    await page.getByRole("textbox", { name: "Search the knowledge base" }).fill(word);
    await page.getByRole("button", { name: "Search", exact: true }).click();
    const results = page.getByRole("list", { name: "Search results" });
    await expect(results.getByText(/cartridge lasts six months/)).toBeVisible();
    await expect(page.getByText(/keyword results only/)).toBeVisible();

    const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(axe.violations).toEqual([]);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/knowledge.png`, fullPage: true });
  });
});
