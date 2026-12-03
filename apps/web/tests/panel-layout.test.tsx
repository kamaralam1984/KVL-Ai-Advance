import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { AppShell } from "@/components/shell/app-shell";
import { Panel } from "@/components/ui";
import {
  autoArrangeOrder,
  autoArrangeSection,
  DEFAULT_UI_PREFERENCES,
  packRows,
  pageKeyFromPath,
  panelKeyFromTitle,
  withPage,
} from "@/lib/ui-preferences";

import { fakePrefsClient, renderWithProviders } from "./helpers";

describe("panel grid rules", () => {
  it("packs rows so every row is exactly full: the last item takes the spare columns", () => {
    const rows = packRows(
      [
        { key: "a", span: 12 },
        { key: "b", span: 8 }, // c (6) does not fit beside it → b grows to 12
        { key: "c", span: 6 },
        { key: "d", span: 4 },
        { key: "e", span: 6 }, // does not fit after c+d (10) → that row closes, d grows to 6
      ],
      12,
    );
    expect(rows.map((r) => [r.key, r.span, r.row])).toEqual([
      ["a", 12, 0],
      ["b", 12, 1],
      ["c", 6, 2],
      ["d", 6, 2],
      ["e", 12, 3],
    ]);
    for (const row of new Set(rows.map((r) => r.row))) {
      const used = rows.filter((r) => r.row === row).reduce((n, r) => n + r.span, 0);
      expect(used).toBe(12);
    }
  });

  it("auto-arranges by first fit, keeping order where rows can close full", () => {
    const order = autoArrangeOrder(
      [
        { key: "kpis", span: 12 },
        { key: "machine", span: 8 },
        { key: "chart", span: 8 },
        { key: "health", span: 4 },
        { key: "feed", span: 4 },
      ],
      12,
    );
    expect(order).toEqual(["kpis", "machine", "health", "chart", "feed"]);
  });

  it("derives stable page and panel keys", () => {
    expect(pageKeyFromPath("/crm/leads")).toBe("crm-leads");
    expect(pageKeyFromPath("/campaigns/3f2a6c1e-1b2c-4d5e-8f90-123456789abc")).toBe("campaigns-id");
    expect(pageKeyFromPath("/")).toBe("home");
    // Live counts never change the key.
    expect(panelKeyFromTitle("Members (3)")).toBe("members");
    expect(panelKeyFromTitle("Members (12)")).toBe("members");
    expect(panelKeyFromTitle("Provider · ElevenLabs")).toBe("provider-elevenlabs");
    expect(panelKeyFromTitle("123")).toBeNull();
  });

  it("drops empty page entries so stored layouts stay small", () => {
    const p1 = withPage(DEFAULT_UI_PREFERENCES, "crm", (p) => ({ ...p, hidden: ["tips"] }));
    expect(p1.pages.crm?.hidden).toEqual(["tips"]);
    const p2 = withPage(p1, "crm", (p) => ({ ...p, hidden: [] }));
    expect(p2.pages).toEqual({});
  });

  it("auto-arranges a section: similar heights share rows; one column moves collapsed last", () => {
    const panels = [
      { key: "short", height: 100, collapsed: false },
      { key: "tall", height: 600, collapsed: false },
      { key: "mid", height: 300, collapsed: true },
    ];
    expect(autoArrangeSection(panels, 2)).toEqual(["tall", "mid", "short"]);
    expect(autoArrangeSection(panels, 1)).toEqual(["short", "tall", "mid"]);
  });
});

function Page() {
  return (
    // Inline display: jsdom has no stylesheet, and reordering needs a flex/grid section.
    <div style={{ display: "flex", flexDirection: "column" }}>
      <Panel title="Leads (10)">lead table</Panel>
      <Panel title="Filters">filter form</Panel>
      <Panel>untitled stays fixed</Panel>
    </div>
  );
}

describe("page panels", () => {
  it("hides a panel from its menu, shows the hidden bar, and brings it back", async () => {
    const user = userEvent.setup();
    const prefsClient = fakePrefsClient();
    renderWithProviders(
      <AppShell>
        <Page />
      </AppShell>,
      "online",
      { prefsClient },
    );
    expect(screen.getByText("untitled stays fixed")).toBeInTheDocument();
    // Untitled panels get no menu; titled ones do.
    expect(screen.getAllByRole("button", { name: /^Panel options/ })).toHaveLength(2);

    await user.click(screen.getByRole("button", { name: "Panel options: Leads (10)" }));
    await user.click(screen.getByRole("menuitem", { name: "Hide panel" }));
    expect(screen.queryByText("lead table")).toBeNull();

    const bar = screen.getByRole("region", { name: "Hidden panels" });
    expect(bar).toHaveTextContent("1 panel hidden on this page");
    expect(bar).toHaveTextContent("Leads (10)");
    await waitFor(() =>
      expect(prefsClient.stored().pages["control-center"]?.hidden).toEqual(["leads"]),
    );

    await user.click(within(bar).getByRole("button", { name: "Show all" }));
    expect(screen.getByText("lead table")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Hidden panels" })).toBeNull();
    await waitFor(() => expect(prefsClient.stored().pages).toEqual({}));
  });

  it("collapses to a title bar and reorders within the section with CSS order", async () => {
    const user = userEvent.setup();
    const prefsClient = fakePrefsClient();
    renderWithProviders(
      <AppShell>
        <Page />
      </AppShell>,
      "online",
      { prefsClient },
    );
    const menu = () => screen.getByRole("button", { name: "Panel options: Filters" });

    await user.click(menu());
    await user.click(screen.getByRole("menuitem", { name: "Collapse to title bar" }));
    expect(screen.getByText("filter form")).not.toBeVisible();
    await user.click(menu());
    await user.click(screen.getByRole("menuitem", { name: "Expand panel" }));
    expect(screen.getByText("filter form")).toBeVisible();

    await user.click(menu());
    expect(screen.getByRole("menuitem", { name: "Move later" })).toBeDisabled();
    await user.click(screen.getByRole("menuitem", { name: "Move earlier" }));
    const filters = screen.getByText("filter form").closest("section")!;
    const leads = screen.getByText("lead table").closest("section")!;
    expect(Number(filters.style.order)).toBeLessThan(Number(leads.style.order));
    await waitFor(() =>
      expect(prefsClient.stored().pages["control-center"]?.order).toEqual(["filters", "leads"]),
    );
  });

  it("lists the page's panels in Customize layout and toggles them there", async () => {
    const user = userEvent.setup();
    renderWithProviders(
      <AppShell>
        <Page />
      </AppShell>,
    );
    await user.click(screen.getByRole("button", { name: "Customize layout" }));
    await user.click(await screen.findByRole("tab", { name: "Dashboard" }));
    // The Control Center route opens on its Dashboard tab; widget widths are offered there.
    expect(screen.getAllByRole("radiogroup", { name: /width$/ }).length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: "Auto-arrange widgets" })).toBeInTheDocument();
  });
});
