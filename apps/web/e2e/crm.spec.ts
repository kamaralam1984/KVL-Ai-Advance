import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const SHOTS = process.env.SCREENSHOT_DIR;

// Uses the shared signed-in owner + workspace from auth.setup.ts.

test.describe("CRM", () => {
  test.beforeEach(() => {
    test.skip(test.info().project.name !== "desktop", "CRM journey runs once, on desktop");
  });

  test("create, edit, protect, import, filter and export leads", async ({ page }) => {
    test.setTimeout(120_000);
    const stamp = Date.now().toString().slice(-6);

    // Create a lead.
    await page.goto("/crm/leads/new");
    await page.getByRole("textbox", { name: "First name" }).fill(`Asha${stamp}`);
    await page.getByRole("textbox", { name: "Last name" }).fill("Rao");
    await page.getByRole("textbox", { name: "Phone" }).fill(`98${stamp}11`);
    await page.getByRole("textbox", { name: "Company" }).fill("Rao Traders");
    await page.getByRole("button", { name: "Create lead" }).click();
    await expect(page.getByRole("heading", { level: 1, name: `Asha${stamp} Rao` })).toBeVisible();
    await expect(page.getByText(`+9198${stamp}11`)).toBeVisible();
    await expect(page.getByText("Consent unknown").first()).toBeVisible();

    // Note + do-not-contact (audited, reason required).
    await page.getByRole("textbox", { name: "New note" }).fill("Asked for a callback next week");
    await page.getByRole("button", { name: "Add note" }).click();
    await expect(page.getByText("Asked for a callback next week")).toBeVisible();
    await page.getByRole("button", { name: "Mark do-not-contact" }).click();
    await page
      .getByRole("dialog")
      .getByRole("textbox", { name: "Reason" })
      .fill("Opted out on call");
    await page.getByRole("dialog").getByRole("button", { name: "Save" }).click();
    await expect(page.getByText("Do not contact").first()).toBeVisible();
    await expect(page.getByRole("list", { name: "Lead history" })).toContainText(
      "Marked do-not-contact",
    );
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/crm-lead-profile.png`, fullPage: true });

    // Import a CSV through the wizard.
    await page.goto("/crm/import");
    // Wait for client-rendered data so the form is hydrated before we interact.
    await expect(
      page
        .getByRole("table", { name: "Recent imports" })
        .or(page.getByText("No imports yet"))
        .first(),
    ).toBeVisible();
    const csv = `Name,Mobile,Email,Tags\nBilal${stamp} Khan,98${stamp}22,bilal${stamp}@example.com,VIP\nBad Row,123,,\n`;
    await page
      .getByLabel("CSV or Excel (.xlsx) file")
      .setInputFiles({ name: "leads.csv", mimeType: "text/csv", buffer: Buffer.from(csv) });
    await page.getByRole("button", { name: "Upload and continue" }).click();
    await expect(page.getByRole("combobox", { name: "Import Mobile as" })).toHaveValue("phone");
    await page.getByRole("button", { name: "Check rows" }).click();
    await expect(page.getByText(/Row 3:/)).toBeVisible();
    await page.getByRole("button", { name: "Import 1 valid row(s)" }).click();
    await expect(page.getByRole("heading", { name: "Import complete" })).toBeVisible();
    await expect(
      page
        .locator('[aria-label="Import results"]')
        .getByText("Created", { exact: true })
        .locator(".."),
    ).toContainText("1");
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/crm-import.png`, fullPage: true });

    // Search + filter the list.
    await page.goto("/crm/leads");
    await page.getByRole("searchbox", { name: /Search leads/ }).fill(`Bilal${stamp}`);
    await expect(page).toHaveURL(new RegExp(`q=Bilal${stamp}`));
    await expect(page.getByRole("link", { name: `Bilal${stamp} Khan` })).toBeVisible();
    await expect(page.getByRole("link", { name: `Asha${stamp} Rao` })).toHaveCount(0);
    await page.getByRole("searchbox", { name: /Search leads/ }).fill("");
    await page.getByRole("button", { name: /Filters/ }).click();
    await page.getByRole("combobox", { name: "Contact eligibility" }).selectOption("restricted");
    await expect(page.getByRole("link", { name: `Asha${stamp} Rao` })).toBeVisible();
    await expect(page.getByRole("link", { name: `Bilal${stamp} Khan` })).toHaveCount(0);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/crm-leads.png`, fullPage: true });

    // Export (CSV download, formula-safe).
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: /^Export/ }).click();
    const file = await download;
    expect(file.suggestedFilename()).toMatch(/^leads-.*\.csv$/);
  });

  test("CRM pages have no serious accessibility violations", async ({ page }) => {
    for (const path of ["/crm", "/crm/leads", "/crm/leads/new", "/crm/import", "/crm/settings"]) {
      await page.goto(path);
      await page.waitForLoadState("networkidle");
      const results = await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
        .analyze();
      const serious = results.violations.filter(
        (v) => v.impact === "serious" || v.impact === "critical",
      );
      expect(
        serious.map(
          (v) => `${path}: ${v.id} → ${v.nodes.map((n) => n.html.slice(0, 100)).join(" | ")}`,
        ),
      ).toEqual([]);
    }
  });
});
