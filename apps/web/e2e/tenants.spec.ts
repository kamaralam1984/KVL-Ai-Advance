import { expect, test } from "@playwright/test";

import {
  createWorkspace,
  emailLink,
  registerAndVerify,
  signIn,
  toPath,
  uniqueEmail,
} from "./support";

const SHOTS = process.env.SCREENSHOT_DIR;

test.use({ storageState: { cookies: [], origins: [] } });

test.describe("multi-tenant workspaces", () => {
  test.beforeEach(() => {
    test.skip(test.info().project.name !== "desktop", "journey runs once, on desktop");
  });

  test("invite → accept → switch workspaces → isolation → removal", async ({ page, browser }) => {
    test.setTimeout(180_000);
    const stamp = Date.now();
    const ownerEmail = uniqueEmail("owner");
    const memberEmail = uniqueEmail("member");
    const alpha = `Alpha ${stamp}`;
    const bravo = `Bravo ${stamp}`;

    // Owner creates a workspace and invites a teammate as Agent.
    await registerAndVerify(page, ownerEmail);
    await signIn(page, ownerEmail);
    await expect(page).toHaveURL(/\/workspaces$/);
    await createWorkspace(page, alpha);
    await expect(
      page.getByRole("button", { name: `Workspace: ${alpha}. Switch workspace` }),
    ).toBeVisible();
    await page.goto("/workspace/settings");
    await page.getByRole("tab", { name: "Invitations" }).click();
    await page.getByLabel("Email address").fill(memberEmail);
    await page.getByLabel("Role", { exact: true }).selectOption("agent");
    await page.getByRole("button", { name: "Send invitation" }).click();
    await expect(page.getByRole("cell", { name: new RegExp(memberEmail) })).toBeVisible();
    if (SHOTS)
      await page.screenshot({ path: `${SHOTS}/workspace-invitations.png`, fullPage: true });
    const alphaId = await page.evaluate(async () => {
      const r = await fetch("/api/v1/auth/me");
      return ((await r.json()) as { active_tenant: { id: string } }).active_tenant.id;
    });

    // Teammate signs up, accepts via the emailed link, lands in Alpha as Agent.
    const memberCtx = await browser.newContext();
    const member = await memberCtx.newPage();
    await registerAndVerify(member, memberEmail);
    await signIn(member, memberEmail);
    await expect(member).toHaveURL(/\/workspaces$/);
    const invite = await emailLink(memberEmail, /invited to/, "/invitations/accept");
    await member.goto(toPath(invite));
    await expect(member.getByRole("heading", { name: `Join ${alpha}` })).toBeVisible();
    await expect.poll(() => new URL(member.url()).hash).toBe("");
    await member.getByRole("button", { name: "Accept and open workspace" }).click();
    await expect(member).toHaveURL(/\/control-center$/);
    await expect(
      member.getByRole("button", { name: `Workspace: ${alpha}. Switch workspace` }),
    ).toBeVisible();

    // Agent sees only what the role allows (server enforced; UI mirrors it).
    await member.goto("/workspace/settings");
    await expect(member.getByRole("tab", { name: "Members", exact: true })).toBeVisible();
    await expect(member.getByRole("tab", { name: "Invitations" })).toHaveCount(0);
    const patch = await member.request.patch(`/api/v1/tenants/${alphaId}`, {
      data: { name: "Taken over" },
      headers: {
        "X-CSRF-Token": (await memberCtx.cookies()).find((c) => c.name === "kvl_csrf")?.value ?? "",
      },
    });
    expect(patch.status()).toBe(403);

    // Teammate creates their own workspace, then switches back through the switcher.
    await createWorkspace(member, bravo);
    await member.getByRole("button", { name: `Workspace: ${bravo}. Switch workspace` }).click();
    const list = member.getByRole("list", { name: "Workspaces" });
    await expect(list.getByRole("button")).toHaveCount(2);
    if (SHOTS) await member.screenshot({ path: `${SHOTS}/workspace-switcher.png` });
    await list.getByRole("button", { name: new RegExp(alpha) }).click();
    await expect(member).toHaveURL(/\/control-center$/);
    await expect(
      member.getByRole("button", { name: `Workspace: ${alpha}. Switch workspace` }),
    ).toBeVisible();

    // Isolation: the owner of Alpha cannot see Bravo at all.
    const bravoId = await member.evaluate(async () => {
      const r = await fetch("/api/v1/tenants");
      const body = (await r.json()) as { tenants: { id: string; name: string }[] };
      return body.tenants.find((t) => t.name.startsWith("Bravo"))?.id ?? "";
    });
    const peek = await page.request.get(`/api/v1/tenants/${bravoId}/members`);
    expect(peek.status()).toBe(404);
    const ownerList = await page.request.get("/api/v1/tenants");
    expect(JSON.stringify(await ownerList.json())).not.toContain(bravo);

    // Owner removes the teammate; the teammate loses Alpha on the next request.
    await page.goto("/workspace/settings");
    await page.getByRole("tab", { name: "Members", exact: true }).click();
    const row = page.getByRole("row", { name: new RegExp(memberEmail) });
    await row.getByRole("button", { name: "Remove" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Remove member" }).click();
    await expect(page.getByRole("row", { name: new RegExp(memberEmail) })).toHaveCount(0);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/workspace-members.png`, fullPage: true });

    await member.goto("/control-center");
    await expect(member).toHaveURL(/\/workspaces$/);
    await expect(member.getByText(bravo)).toBeVisible();
    await expect(member.getByText(alpha)).toHaveCount(0);
    expect((await member.request.get(`/api/v1/tenants/${alphaId}`)).status()).toBe(404);

    // Audit trail records it.
    await page.getByRole("tab", { name: "Audit log" }).click();
    await expect(page.getByRole("cell", { name: /Member removed/ })).toBeVisible();
    await expect(page.getByRole("cell", { name: /Invitation accepted/ })).toBeVisible();
    await memberCtx.close();
  });
});
