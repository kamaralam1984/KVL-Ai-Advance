import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { AppShell } from "@/components/shell/app-shell";
import { ApiError } from "@/lib/api/client";
import { SIDEBAR_SLUGS, TOPNAV_SLUGS } from "@/lib/navigation";
import {
  arrange,
  arrangeSidebar,
  clampSidebarWidth,
  DEFAULT_UI_PREFERENCES,
  moveItem,
  SIDEBAR_WIDTH,
} from "@/lib/ui-preferences";

import { fakePrefsClient, renderWithProviders } from "./helpers";

describe("layout rules", () => {
  it("applies stored order, ignores unknown keys and keeps new items at their default slot", () => {
    const r = arrange(["a", "b", "c", "d"] as const, { order: ["c", "zzz", "a"], hidden: ["d"] });
    // b and d were never ordered: b follows its default predecessor a, d follows c.
    expect(r.all).toEqual(["c", "d", "a", "b"]);
    expect(r.visible).toEqual(["c", "a", "b"]);
    expect(r.hidden).toEqual(["d"]);
  });

  it("puts pinned modules first and never pins a hidden one", () => {
    const r = arrangeSidebar(["a", "b", "c"] as const, {
      order: [],
      hidden: ["c"],
      pinned: ["b", "c"],
      width: null,
    });
    expect(r.pinned).toEqual(["b"]);
    expect(r.rest).toEqual(["a"]);
  });

  it("moves items and clamps the sidebar width to its steps and bounds", () => {
    expect(moveItem(["a", "b", "c"], 0, 2)).toEqual(["b", "c", "a"]);
    expect(moveItem(["a", "b", "c"], 2, 0)).toEqual(["c", "a", "b"]);
    expect(clampSidebarWidth(10)).toBe(SIDEBAR_WIDTH.min);
    expect(clampSidebarWidth(9999)).toBe(SIDEBAR_WIDTH.max);
    expect(clampSidebarWidth(301)).toBe(304);
  });
});

function modulesNav() {
  return screen.getByRole("navigation", { name: "Modules" });
}

describe("Customize layout panel", () => {
  it("applies a stored layout from the account: order, hidden, pinned, width, top bar", async () => {
    const prefsClient = fakePrefsClient({
      ...DEFAULT_UI_PREFERENCES,
      sidebar: { order: [], hidden: ["billing"], pinned: ["crm"], width: 320 },
      topnav: { order: ["crm", ...TOPNAV_SLUGS.filter((x) => x !== "crm")], hidden: ["reports"] },
    });
    renderWithProviders(<AppShell>content</AppShell>, "online", { prefsClient });

    await waitFor(() =>
      expect(within(modulesNav()).queryByRole("link", { name: /Billing/ })).toBeNull(),
    );
    const links = within(modulesNav()).getAllByRole("link");
    expect(links[0]).toHaveTextContent("CRM & Leads"); // pinned first
    expect(within(modulesNav()).getByText("Pinned")).toBeInTheDocument();
    expect(screen.getByRole("complementary", { name: "Primary" })).toHaveStyle({ width: "320px" });

    const top = screen.getByRole("navigation", { name: "Sections" });
    const topLinks = within(top).getAllByRole("link");
    expect(topLinks[0]).toHaveTextContent("CRM");
    expect(within(top).queryByRole("link", { name: "Reports" })).toBeNull();
    expect(topLinks).toHaveLength(TOPNAV_SLUGS.length - 1);
  });

  it("hides, pins and reorders by keyboard, then saves once to the account", async () => {
    const user = userEvent.setup();
    const prefsClient = fakePrefsClient();
    renderWithProviders(<AppShell>content</AppShell>, "online", { prefsClient });
    await waitFor(() => expect(prefsClient.get).toHaveBeenCalled());

    await user.click(screen.getByRole("button", { name: "Customize layout" }));
    // The panel opens on what the user is looking at (here the Control Center).
    await user.click(await screen.findByRole("tab", { name: "Sidebar" }));
    const list = await screen.findByRole("list", { name: "Sidebar modules" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(SIDEBAR_SLUGS.length);

    await user.click(within(list).getByRole("button", { name: "Hide Billing & Plans" }));
    await user.click(within(list).getByRole("button", { name: "Pin Dialer (Manual) to the top" }));
    const grip = within(list).getByRole("button", { name: /Move AI Call Machine, position 2/ });
    grip.focus();
    await user.keyboard("{ArrowUp}");
    expect(screen.getByText(/AI Call Machine moved to position 1/)).toBeInTheDocument();

    // Applied immediately in the sidebar…
    expect(within(modulesNav()).queryByRole("link", { name: /Billing/ })).toBeNull();
    expect(within(modulesNav()).getAllByRole("link")[0]).toHaveTextContent("Dialer (Manual)");

    // …and saved once after the pause (debounced), with the full layout.
    await waitFor(() => expect(prefsClient.save).toHaveBeenCalledTimes(1), { timeout: 2000 });
    const saved = prefsClient.stored();
    expect(saved.sidebar.hidden).toEqual(["billing"]);
    expect(saved.sidebar.pinned).toEqual(["dialer"]);
    expect(saved.sidebar.order.slice(0, 2)).toEqual(["ai-call-machine", "control-center"]);
    expect(await screen.findByText("Saved to your account.")).toBeInTheDocument();
  });

  it("keeps at least one item visible", async () => {
    const user = userEvent.setup();
    const prefsClient = fakePrefsClient({
      ...DEFAULT_UI_PREFERENCES,
      topnav: { order: [], hidden: TOPNAV_SLUGS.filter((s) => s !== "crm") },
    });
    renderWithProviders(<AppShell>content</AppShell>, "online", { prefsClient });
    await waitFor(() => expect(prefsClient.get).toHaveBeenCalled());
    await user.click(screen.getByRole("button", { name: "Customize layout" }));
    await user.click(screen.getByRole("tab", { name: "Top bar" }));
    const list = await screen.findByRole("list", { name: "Top bar links" });
    expect(within(list).getByRole("button", { name: "Hide CRM & Leads" })).toBeDisabled();
  });

  it("rolls back and says so when the save fails — never a fake success", async () => {
    const user = userEvent.setup();
    const prefsClient = fakePrefsClient();
    prefsClient.save = vi.fn(async () => {
      throw new ApiError("http", "Too many requests.", 429, "rate_limited");
    });
    renderWithProviders(<AppShell>content</AppShell>, "online", { prefsClient });
    await waitFor(() => expect(prefsClient.get).toHaveBeenCalled());

    await user.click(screen.getByRole("button", { name: "Customize layout" }));
    // The panel opens on what the user is looking at (here the Control Center).
    await user.click(await screen.findByRole("tab", { name: "Sidebar" }));
    const list = await screen.findByRole("list", { name: "Sidebar modules" });
    await user.click(within(list).getByRole("button", { name: "Hide Billing & Plans" }));
    expect(within(modulesNav()).queryByRole("link", { name: /Billing/ })).toBeNull();

    expect(await screen.findByText("Layout not saved", {}, { timeout: 2000 })).toBeInTheDocument();
    expect(within(modulesNav()).getByRole("link", { name: /Billing/ })).toBeInTheDocument();
    expect(screen.getByText(/Not saved — the last saved layout was restored/)).toBeInTheDocument();
  });

  it("resets to the default layout only after confirmation", async () => {
    const user = userEvent.setup();
    const prefsClient = fakePrefsClient({
      ...DEFAULT_UI_PREFERENCES,
      sidebar: { order: [], hidden: ["billing"], pinned: [], width: 300 },
    });
    renderWithProviders(<AppShell>content</AppShell>, "online", { prefsClient });
    await waitFor(() =>
      expect(within(modulesNav()).queryByRole("link", { name: /Billing/ })).toBeNull(),
    );
    await user.click(screen.getByRole("button", { name: "Customize layout" }));
    await user.click(screen.getByRole("button", { name: "Reset to default" }));
    expect(prefsClient.reset).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Reset layout" }));
    await waitFor(() => expect(prefsClient.reset).toHaveBeenCalledTimes(1));
    expect(within(modulesNav()).getByRole("link", { name: /Billing/ })).toBeInTheDocument();
  });

  it("resizes the sidebar from its edge with the keyboard", async () => {
    const user = userEvent.setup();
    const prefsClient = fakePrefsClient();
    renderWithProviders(<AppShell>content</AppShell>, "online", { prefsClient });
    await waitFor(() => expect(prefsClient.get).toHaveBeenCalled());
    const handle = screen.getByRole("separator", { name: "Resize sidebar" });
    expect(handle).toHaveAttribute("aria-valuenow", String(SIDEBAR_WIDTH.default));
    act(() => handle.focus());
    await user.keyboard("{ArrowRight}{ArrowRight}");
    expect(handle).toHaveAttribute("aria-valuenow", String(SIDEBAR_WIDTH.default + 16));
    await user.keyboard("{End}");
    expect(handle).toHaveAttribute("aria-valuenow", String(SIDEBAR_WIDTH.max));
    await waitFor(() => expect(prefsClient.stored().sidebar.width).toBe(SIDEBAR_WIDTH.max), {
      timeout: 2000,
    });
  });
});
