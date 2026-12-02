import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const SHOTS = process.env.SCREENSHOT_DIR;

// Uses the shared signed-in owner + workspace from auth.setup.ts. No carrier is connected
// with working credentials, so the dialer must refuse to call — never fake a call.

test.describe("Dialer", () => {
  test("number entry, validation, settings, favorites and lead lookup", async ({ page }) => {
    test.setTimeout(90_000);
    await page.goto("/dialer");
    const input = page.getByLabel("Number to call");
    await expect(input).toBeVisible();
    const call = page.getByRole("button", { name: "Call", exact: true });
    await expect(call).toBeDisabled();

    // Keypad + keyboard + backspace/clear.
    const pad = page.getByRole("group", { name: "Dial pad" });
    for (const k of ["9", "8", "7", "6", "5"]) await pad.getByRole("button", { name: k }).click();
    await expect(input).toHaveValue("98765");
    await page.getByRole("button", { name: "Delete last digit" }).click();
    await expect(input).toHaveValue("9876");
    await page.getByRole("button", { name: "Clear number" }).click();
    await expect(input).toHaveValue("");
    await input.fill("98765 43210"); // workspace region (en-IN) → +91
    await expect(page.getByText(/\+91 98765 43210 · IN/)).toBeVisible();
    await input.fill("12345");
    await expect(page.locator("#dialer-number-status")).toContainText(/not valid|recognisable/);
    // Still no call: no connected provider in this workspace.
    await expect(call).toBeDisabled();

    // Per-user settings: bridge phone is validated by the API.
    await page.getByRole("button", { name: "Dialer settings", exact: true }).click();
    const dialog = page.getByRole("dialog", { name: "Dialer settings" });
    await dialog.getByLabel("Your bridge phone").fill("12");
    await dialog.getByRole("button", { name: "Save settings" }).click();
    await expect(dialog.getByText(/phone number/i).last()).toBeVisible();
    await dialog.getByLabel("Your bridge phone").fill("+91 98765 00001");
    await dialog.getByRole("button", { name: "Save settings" }).click();
    await expect(dialog).toBeHidden();

    // Favorites: save the current (valid) number; it's private and only fills the dialer.
    const stamp = Date.now() % 100000;
    const fav = `+9198${String(stamp).padStart(5, "0")}123`;
    await input.fill(fav);
    await expect(page.getByText(/· IN/)).toBeVisible();
    await page.getByRole("tab", { name: "Favorites" }).click();
    await page.getByRole("button", { name: "Save current number" }).click();
    const list = page.getByRole("list", { name: "Favorites" });
    await expect(list.getByText(fav).first()).toBeVisible();
    await page.getByRole("button", { name: "Clear number" }).click();
    // Match the whole number: favorites from earlier runs (same user) can share digits.
    await list.getByRole("button", { name: new RegExp(`^Use \\${fav}\\b`) }).click();
    await expect(input).toHaveValue(fav);

    // Lead lookup: context only; "Use this number" needs consent.
    // Unique phone per run: desktop/tablet/mobile share one workspace, and a repeated
    // phone would be refused as a duplicate lead.
    const created = await page.request.post(`/api/v1/tenants/${await tenantId(page)}/crm/leads`, {
      data: {
        first_name: `Dial${stamp}`,
        last_name: "Lead",
        phone: `+9198123${String(stamp).padStart(5, "0")}`,
      },
      headers: await csrfHeader(page),
    });
    expect(created.ok(), await created.text()).toBeTruthy();
    await page.getByRole("tab", { name: "Leads" }).click();
    await page.getByLabel("Search leads by name, phone or company").fill(`Dial${stamp}`);
    await page.getByRole("button", { name: new RegExp(`Dial${stamp} Lead`) }).click();
    await expect(page.getByText("Consent unknown").first()).toBeVisible();
    await expect(page.getByRole("button", { name: "Use this number" })).toBeDisabled();

    const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(axe.violations).toEqual([]);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/dialer.png`, fullPage: true });
  });
});

async function tenantId(page: import("@playwright/test").Page): Promise<string> {
  const me = await (await page.request.get("/api/v1/auth/me")).json();
  return me.active_tenant.id as string;
}

async function csrfHeader(page: import("@playwright/test").Page): Promise<Record<string, string>> {
  const cookies = await page.context().cookies();
  const csrf = cookies.find((c) => c.name.endsWith("kvl_csrf"))?.value ?? "";
  return { "X-CSRF-Token": csrf };
}
