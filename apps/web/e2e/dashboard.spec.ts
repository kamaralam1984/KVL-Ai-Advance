import AxeBuilder from "@axe-core/playwright";
import { expect, type Request, test } from "@playwright/test";

const SHOTS = process.env.SCREENSHOT_DIR;

// Uses the shared signed-in user + workspace created by auth.setup.ts.

test("dashboard shows verified workspace data and truthful unavailable states", async ({
  page,
}) => {
  const dashboardCalls: string[] = [];
  page.on("request", (r: Request) => {
    const u = new URL(r.url());
    if (u.pathname.includes("/dashboard/"))
      dashboardCalls.push(u.pathname.split("/dashboard/")[1] + u.search);
  });
  await page.goto("/control-center");
  const members = page.getByLabel(/^Active members: /);
  await expect(members).toHaveText("1"); // the shared user is the only member
  // Real counts from telephony_calls: this workspace placed no calls → 0, never invented.
  await expect(page.getByLabel(/^Calls: 0/)).toHaveText("0");
  await expect(page.getByText("No calls in progress")).toBeVisible();
  await expect(page.getByRole("tab", { name: "Workspace activity" })).toBeVisible();
  await expect(page.getByText(/workspace events?\./).first()).toBeVisible();

  // One request per resource on load (no duplicate fetching).
  await page.waitForLoadState("networkidle");
  const counts = dashboardCalls.reduce<Record<string, number>>((acc, c) => {
    const key = c.split("?")[0] + (c.includes("series=calls") ? ":calls" : "");
    acc[key] = (acc[key] ?? 0) + 1;
    return acc;
  }, {});
  for (const [key, n] of Object.entries(counts)) expect(n, key).toBe(1);
  expect(Object.keys(counts).sort()).toEqual(
    [
      "activity",
      "campaigns",
      "chart",
      "chart:calls",
      "live-calls",
      "overview",
      "system-health",
    ].sort(),
  );

  // Range filter refetches the overview with the new period.
  const next = page.waitForRequest((r) => r.url().includes("/dashboard/overview?range=30d"));
  await page.getByRole("radio", { name: "Last 30 days" }).click();
  await next;
  await expect(page.getByRole("heading", { name: /Key metrics · Last 30 days/ })).toBeVisible();
});

test("quick actions navigate to real destinations", async ({ page }) => {
  await page.goto("/control-center");
  const actions = page.locator("section", {
    has: page.getByRole("heading", { name: "Quick actions" }),
  });
  await expect(actions.getByRole("link", { name: /Open dialer/ })).toHaveAttribute(
    "href",
    "/dialer",
  );
  await expect(actions.getByRole("link", { name: /Train AI Brain/ })).toHaveAttribute(
    "href",
    "/knowledge",
  );
  await actions.getByRole("link", { name: /Invite team member/ }).click();
  await expect(page).toHaveURL(/\/workspace\/settings\?tab=invitations$/);
  await expect(page.getByRole("tab", { name: "Invitations", selected: true })).toBeVisible();
});

test("sidebar collapses and remembers it", async ({ page, isMobile }) => {
  test.skip(isMobile || (page.viewportSize()?.width ?? 0) < 1024, "sidebar is a drawer below lg");
  await page.goto("/control-center");
  const sidebar = page.getByRole("complementary", { name: "Primary" });
  await sidebar.getByRole("button", { name: "Collapse sidebar" }).click();
  await expect(sidebar).toHaveAttribute("data-collapsed", "true");
  await page.reload();
  await expect(sidebar).toHaveAttribute("data-collapsed", "true");
  await expect(sidebar.getByRole("link", { name: "Control Center" })).toBeVisible();
  await sidebar.getByRole("button", { name: "Expand sidebar" }).click();
  await expect(sidebar).not.toHaveAttribute("data-collapsed");
});

test("key pages have no serious accessibility violations", async ({ page }, info) => {
  for (const path of [
    "/control-center",
    "/workspace/settings",
    "/account/security",
    "/workspaces",
  ]) {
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
        (v) => `${path}: ${v.id} → ${v.nodes.map((n) => n.html.slice(0, 120)).join(" | ")}`,
      ),
      info.project.name,
    ).toEqual([]);
  }
});

test("dashboard loads within budget", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "measured once");
  await page.goto("/control-center");
  await expect(page.getByLabel(/^Active members: /)).toHaveText(/\d+/);
  const timing = await page.evaluate(() => {
    const nav = performance.getEntriesByType("navigation")[0] as PerformanceNavigationTiming;
    const api = performance
      .getEntriesByType("resource")
      .filter((e) => e.name.includes("/dashboard/"))
      .map((e) => e.duration);
    return {
      dcl: nav.domContentLoadedEventEnd,
      load: nav.loadEventEnd,
      slowestApi: Math.max(...api),
    };
  });
  console.log(`dashboard timing: ${JSON.stringify(timing)}`);
  expect(timing.dcl).toBeLessThan(5_000);
  expect(timing.slowestApi).toBeLessThan(2_000);
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/dashboard-desktop.png`, fullPage: true });
});
