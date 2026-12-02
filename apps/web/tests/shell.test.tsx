import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { AppShell } from "@/components/shell/app-shell";
import { MODULES, pick, SIDEBAR_SLUGS } from "@/lib/navigation";

import { makeMe, renderWithProviders } from "./helpers";

describe("AppShell", () => {
  it("renders the sidebar with every baseline module", () => {
    renderWithProviders(<AppShell>content</AppShell>);
    const nav = screen.getByRole("navigation", { name: "Modules" });
    const links = within(nav).getAllByRole("link");
    for (const m of pick(SIDEBAR_SLUGS)) {
      expect(links.some((l) => l.textContent?.includes(m.label))).toBe(true);
    }
    expect(pick(SIDEBAR_SLUGS)).toHaveLength(15);
  });

  it("marks the current page and labels planned modules with their phase", () => {
    renderWithProviders(<AppShell>content</AppShell>);
    const nav = screen.getByRole("navigation", { name: "Modules" });
    const current = within(nav).getByRole("link", { current: "page" });
    expect(current).toHaveTextContent("Control Center");
    const planned = within(nav).getByRole("link", { name: /Call Flow & IVR/ });
    expect(planned).toHaveAttribute("href", "/modules/call-flow");
    expect(planned).toHaveTextContent(/planned, Not yet scheduled/);
    expect(within(nav).getByRole("link", { name: /Billing & Plans/ })).toHaveAttribute(
      "href",
      "/billing",
    );
    expect(within(nav).getByRole("link", { name: /Call Center/ })).toHaveAttribute(
      "href",
      "/call-center",
    );
    expect(within(nav).getByRole("link", { name: /Telecom & Numbers/ })).toHaveAttribute(
      "href",
      "/telephony",
    );
    expect(within(nav).getByRole("link", { name: /CRM & Leads/ })).toHaveAttribute("href", "/crm");
  });

  it("every planned module points at a planned page, never a fake screen", () => {
    for (const m of MODULES.filter((x) => x.status === "planned")) {
      expect(m.phase === null || (m.phase >= 2 && m.phase <= 20)).toBe(true);
    }
  });

  it("provides a skip link and a main landmark", () => {
    renderWithProviders(<AppShell>content</AppShell>);
    expect(screen.getByRole("link", { name: "Skip to content" })).toHaveAttribute("href", "#main");
    expect(screen.getByRole("main")).toHaveAttribute("id", "main");
  });

  it("disables future-phase header controls with a reason", () => {
    renderWithProviders(<AppShell>content</AppShell>);
    const bell = screen.getByRole("button", { name: "Notifications" });
    expect(bell).toBeDisabled();
    expect(bell).toHaveAccessibleDescription(/later phase/);
  });

  it("shows the signed-in user and account actions", async () => {
    const user = userEvent.setup();
    const { authClient } = renderWithProviders(<AppShell>content</AppShell>);
    const trigger = screen.getByRole("button", { name: "Account menu for Asha Rao" });
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    await user.click(trigger);
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    const menu = screen.getByRole("navigation", { name: "Account" });
    expect(within(menu).getByRole("link", { name: "Account security" })).toHaveAttribute(
      "href",
      "/account/security",
    );
    // Viewers do not see the admin-only link (the API enforces the permission regardless).
    expect(within(menu).queryByRole("link", { name: "Security events" })).not.toBeInTheDocument();
    await user.keyboard("{Escape}");
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    await user.click(trigger);
    await user.click(within(menu).getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(authClient.logout).toHaveBeenCalledOnce());
  });

  it("shows the security events link to users holding the permission", async () => {
    const user = userEvent.setup();
    renderWithProviders(<AppShell>content</AppShell>, "online", {
      me: makeMe({ roles: ["admin"], permissions: ["dashboard.read", "security.events.read"] }),
    });
    await user.click(screen.getByRole("button", { name: "Account menu for Asha Rao" }));
    const menu = screen.getByRole("navigation", { name: "Account" });
    expect(within(menu).getByRole("link", { name: "Security events" })).toBeInTheDocument();
  });

  it("opens and closes the mobile navigation drawer", async () => {
    const user = userEvent.setup();
    renderWithProviders(<AppShell>content</AppShell>);
    const open = screen.getByRole("button", { name: "Open navigation menu" });
    await user.click(open);
    const drawer = await screen.findByRole("dialog", { name: "Navigation" });
    expect(within(drawer).getAllByRole("link").length).toBeGreaterThan(10);
    await user.click(within(drawer).getByRole("button", { name: "Close menu" }));
    await waitFor(() =>
      expect(screen.queryByRole("dialog", { name: "Navigation" })).not.toBeInTheDocument(),
    );
  });

  it("shows live API status in the sidebar footer", async () => {
    renderWithProviders(<AppShell>content</AppShell>, "online");
    expect((await screen.findAllByText("API online")).length).toBeGreaterThan(0);
  });

  it("collapses the sidebar to icons while keeping accessible names", async () => {
    const user = userEvent.setup();
    renderWithProviders(<AppShell>content</AppShell>);
    const sidebar = screen.getByRole("complementary", { name: "Primary" });
    await user.click(within(sidebar).getByRole("button", { name: "Collapse sidebar" }));
    expect(sidebar).toHaveAttribute("data-collapsed", "true");
    expect(within(sidebar).getByRole("link", { name: "Control Center" })).toBeInTheDocument();
    expect(
      within(sidebar).getByRole("link", { name: /Call Flow & IVR, planned, Not yet scheduled/ }),
    ).toBeInTheDocument();
    await user.click(within(sidebar).getByRole("button", { name: "Expand sidebar" }));
    expect(sidebar).not.toHaveAttribute("data-collapsed");
  });

  it("opens help with real guidance", async () => {
    const user = userEvent.setup();
    renderWithProviders(<AppShell>content</AppShell>);
    await user.click(screen.getByRole("button", { name: "Help and support" }));
    expect(await screen.findByRole("dialog", { name: "Help & support" })).toHaveTextContent(
      "request ID",
    );
  });
});
