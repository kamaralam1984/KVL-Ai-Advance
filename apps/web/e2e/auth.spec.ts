import { expect, test } from "@playwright/test";

import {
  createWorkspace,
  emailLink,
  NEW_PASSWORD,
  PASSWORD,
  registerAndVerify,
  signIn,
  toPath,
  uniqueEmail,
} from "./support";

const SHOTS = process.env.SCREENSHOT_DIR;

// The full journey (spec §13.7) runs once, on desktop, with its own fresh user.
test.use({ storageState: { cookies: [], origins: [] } });

test.describe("authentication journey", () => {
  test.beforeEach(() => {
    test.skip(test.info().project.name !== "desktop", "journey runs once, on desktop");
  });

  test("register → verify → sign in → protected pages → sign out → recover → sign in", async ({
    page,
  }) => {
    test.setTimeout(120_000); // eleven-step journey incl. two real email round-trips
    const email = uniqueEmail("journey");

    // 0. Protected pages are not reachable anonymously.
    await page.goto("/account/security");
    await expect(page).toHaveURL(/\/login\?next=%2Faccount%2Fsecurity$/);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/login.png` });

    // 1–2. Register and confirm the email address (real SMTP delivery via Mailpit).
    await registerAndVerify(page, email);

    // Unverified-only guard is covered by API tests; here: wrong password is generic.
    await signIn(page, email, "not-the-right-password");
    await expect(page.locator("form").getByRole("alert")).toHaveText(
      "Incorrect email or password.",
    );

    // 3–4. Sign in; a new user first creates a workspace, then lands on the Control Center.
    await signIn(page, email);
    await expect(page).toHaveURL(/\/workspaces$/);
    await expect(page.getByText("You’re not in a workspace yet")).toBeVisible();
    await createWorkspace(page, `Journey ${Date.now()}`);
    await expect(page.getByRole("heading", { level: 1, name: "Control Center" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Account menu for E2E Operator" })).toBeVisible();

    // 5. Session survives a reload.
    await page.reload();
    await expect(page.getByRole("heading", { level: 1, name: "Control Center" })).toBeVisible();

    // 6. Navigate protected pages: account security lists this session.
    await page.getByRole("button", { name: "Account menu for E2E Operator" }).click();
    await page
      .getByRole("navigation", { name: "Account" })
      .getByRole("link", { name: "Account security" })
      .click();
    await expect(page.getByRole("heading", { level: 1, name: "Account security" })).toBeVisible();
    await expect(page.getByText("This device")).toBeVisible();
    await expect(page.getByText("Sign-in").first()).toBeVisible();
    // Phase 20: two-step sign-in is real. Without MFA_ENCRYPTION_KEYS the panel says so honestly.
    await expect(page.getByRole("heading", { name: "Two-step sign-in" })).toBeVisible();
    await expect(
      page
        .getByText(/Two-step sign-in is not configured on this server/)
        .or(page.getByRole("button", { name: "Set up two-step sign-in" })),
    ).toBeVisible();
    // Security events need a privileged role; a new viewer is denied server-side.
    await page.goto("/security/events");
    await expect(
      page.getByRole("alert").filter({ hasText: "You don’t have access to security events" }),
    ).toBeVisible();
    await page.goto("/account/security");
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/account-security.png`, fullPage: true });

    // 7–8. Sign out; protected pages are no longer accessible.
    await page.getByRole("button", { name: "Account menu for E2E Operator" }).click();
    await page
      .getByRole("navigation", { name: "Account" })
      .getByRole("button", { name: "Sign out" })
      .click();
    await expect(page).toHaveURL(/\/login\?reason=signed_out/);
    await expect(page.getByText("You have signed out.")).toBeVisible();
    await page.goto("/control-center");
    await expect(page).toHaveURL(/\/login/);
    const me = await page.request.get("/api/v1/auth/me");
    expect(me.status()).toBe(401);

    // 9. Recover the password.
    await page.goto("/forgot-password");
    await page.getByLabel("Email").fill(email);
    await page.getByRole("button", { name: "Send reset link" }).click();
    await expect(page.getByText(/If an account exists for this email/)).toBeVisible();
    const resetLink = await emailLink(email, /Reset your/, "/reset-password");
    await page.goto(toPath(resetLink));
    await expect(page.getByLabel("New password", { exact: true })).toBeVisible();
    // The single-use token is read once, then removed from the address bar.
    await expect.poll(() => new URL(page.url()).hash).toBe("");
    await page.getByLabel("New password", { exact: true }).fill(NEW_PASSWORD);
    await page.getByLabel("Confirm new password").fill(NEW_PASSWORD);
    await page.getByRole("button", { name: "Save new password" }).click();
    await expect(page).toHaveURL(/\/login\?reason=reset/);

    // The reset link is single-use.
    await page.goto(toPath(resetLink));
    await page.getByLabel("New password", { exact: true }).fill(NEW_PASSWORD);
    await page.getByLabel("Confirm new password").fill(NEW_PASSWORD);
    await page.getByRole("button", { name: "Save new password" }).click();
    await expect(page.getByRole("heading", { name: "Reset link not valid" })).toBeVisible();

    // 10. Old password fails, new password works.
    await signIn(page, email, PASSWORD);
    await expect(page.locator("form").getByRole("alert")).toHaveText(
      "Incorrect email or password.",
    );
    await signIn(page, email, NEW_PASSWORD);
    await expect(page).toHaveURL(/\/control-center$/);

    // 11. Security behaviour: session cookie is HttpOnly + SameSite=Lax; CSRF enforced.
    const cookies = await page.context().cookies();
    const session = cookies.find((c) => c.name === "kvl_session");
    expect(session?.httpOnly).toBe(true);
    expect(session?.sameSite).toBe("Lax");
    expect(await page.evaluate(() => document.cookie)).not.toContain("kvl_session");
    const forged = await page.request.post("/api/v1/auth/logout");
    expect(forged.status()).toBe(403);
  });

  test("an expired session sends the user back to sign-in", async ({ page, context }) => {
    await context.addCookies([
      { name: "kvl_session", value: "stale-session-token-value", url: "http://localhost:3000" },
    ]);
    await page.goto("/account/security");
    await expect(page).toHaveURL(/\/login\?reason=expired&next=%2Faccount%2Fsecurity/);
    await expect(page.getByText("Your session has ended")).toBeVisible();
  });
});
