import { expect, type Page } from "@playwright/test";

/** Mailpit (local SMTP catcher) — reads real delivered emails during E2E runs. */
const MAILPIT = process.env.MAILPIT_URL ?? "http://localhost:8025";
export const PASSWORD = "violet lantern orbit meadow";
export const NEW_PASSWORD = "copper falcon drifting north";
export const AUTH_FILE = "e2e/.auth/user.json";

export function uniqueEmail(tag: string): string {
  return `e2e-${tag}-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.com`;
}

interface MailpitSummary {
  ID: string;
  Subject: string;
}

/** Polls Mailpit for the newest email to `to` whose subject matches, returns its link. */
export async function emailLink(to: string, subject: RegExp, path: string): Promise<string> {
  let link: string | undefined;
  await expect
    .poll(
      async () => {
        const res = await fetch(
          `${MAILPIT}/api/v1/search?query=${encodeURIComponent(`to:"${to}"`)}`,
        );
        const { messages } = (await res.json()) as { messages: MailpitSummary[] };
        const msg = messages.find((m) => subject.test(m.Subject));
        if (!msg) return undefined;
        const full = (await (await fetch(`${MAILPIT}/api/v1/message/${msg.ID}`)).json()) as {
          Text: string;
        };
        link = full.Text.match(new RegExp(`https?://\\S+${path}#token=[A-Za-z0-9_-]+`))?.[0];
        return link;
      },
      { timeout: 15_000, message: `email "${subject}" to ${to}` },
    )
    .toBeTruthy();
  return link as string;
}

/** Same-origin path for a link from an email (base URL may differ inside CI). */
export function toPath(link: string): string {
  const url = new URL(link);
  return url.pathname + url.hash;
}

export async function registerAndVerify(page: Page, email: string, password = PASSWORD) {
  await page.goto("/register");
  await page.getByLabel("Full name").fill("E2E Operator");
  await page.getByLabel("Work email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByLabel("Confirm password").fill(password);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: "Check your inbox" })).toBeVisible();

  const link = await emailLink(email, /Confirm your/, "/verify-email");
  await page.goto(toPath(link));
  await expect(page.getByRole("heading", { name: "Email confirmed" })).toBeVisible();
  // The single-use token is stripped from the address bar after reading.
  expect(new URL(page.url()).hash).toBe("");
}

export async function signIn(page: Page, email: string, password = PASSWORD) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}

/** Creates a workspace through the onboarding wizard and lands on the Control Center. */
export async function createWorkspace(page: Page, name: string) {
  await page.goto("/workspaces/new");
  await page.getByRole("textbox", { name: "Business or workspace name" }).fill(name);
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByText(/is available$/)).toBeVisible();
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(page).toHaveURL(/\/control-center$/);
}
