import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import ControlCenterPage from "@/app/(app)/(workspace)/control-center/page";
import { api, ApiError } from "@/lib/api/client";
import type { ChartData, Metric, Overview, SystemHealth } from "@/lib/api/contracts";

import { makeMe, renderWithProviders } from "./helpers";

const PERIOD = {
  range: "today" as const,
  timezone: "Asia/Kolkata",
  start: "2026-11-29T18:30:00Z",
  end: "2026-11-30T06:00:00Z",
  previous_start: "2026-11-29T07:00:00Z",
  previous_end: "2026-11-29T18:30:00Z",
  granularity: "hour" as const,
};
const m = (key: string, label: string, over: Partial<Metric> = {}): Metric => ({
  key,
  label,
  status: "ok",
  value: null,
  previous_value: null,
  unit: "count",
  definition: `${label} definition.`,
  source: "test",
  available_in_phase: null,
  ...over,
});
const OVERVIEW: Overview = {
  tenant_id: "33333333-3333-3333-3333-333333333333",
  generated_at: "2026-11-30T06:00:00Z",
  definitions_version: "2026-11-30.1",
  period: PERIOD,
  kpis: [
    m("calls_initiated", "Calls", { value: 0, previous_value: 5 }),
    m("calls_connected", "Connected", { status: "restricted" }),
    m("call_cost", "Call cost", {
      status: "unavailable",
      available_in_phase: 19,
      unit: "currency",
    }),
    m("members_active", "Active members", { value: 4 }),
    m("members_joined", "New members", { value: 3, previous_value: 1 }),
    m("invitations_pending", "Pending invitations", { status: "restricted" }),
    m("workspace_activity", "Workspace activity", { value: 12, previous_value: 12 }),
  ],
};
const HEALTH: SystemHealth = {
  overall: "operational",
  generated_at: "2026-11-30T06:00:00Z",
  items: [
    {
      key: "api",
      label: "Platform API",
      status: "operational",
      detail: "Responding.",
      source: "x",
      checked_at: "2026-11-30T06:00:00Z",
      available_in_phase: null,
    },
    {
      key: "database",
      label: "Database",
      status: "operational",
      detail: "Responding in 2 ms.",
      source: "x",
      checked_at: "2026-11-30T06:00:00Z",
      available_in_phase: null,
    },
    {
      key: "email",
      label: "Email delivery",
      status: "offline",
      detail: "Email server unreachable.",
      source: "x",
      checked_at: "2026-11-30T06:00:00Z",
      available_in_phase: null,
    },
    {
      key: "telephony",
      label: "Telephony provider",
      status: "not_configured",
      detail: "No telephony provider connected yet.",
      source: "Provider connection tests",
      checked_at: null,
      available_in_phase: null,
    },
    {
      key: "ai_brain",
      label: "AI Brain (LLM + knowledge)",
      status: "not_configured",
      detail: "None.",
      source: "Roadmap",
      checked_at: null,
      available_in_phase: 9,
    },
  ],
};
const CHART: ChartData = {
  series: "workspace_activity",
  available: true,
  period: { ...PERIOD, range: "7d", granularity: "day" },
  buckets: [
    { start: "2026-11-28T18:30:00Z", count: 2 },
    { start: "2026-11-29T18:30:00Z", count: 5 },
  ],
  total: 7,
  generated_at: "2026-11-30T06:00:00Z",
};
const UNAVAILABLE = (phase: number, reason: string) => ({
  available: false as const,
  status: "not_configured" as const,
  reason,
  available_in_phase: phase,
  items: [],
  generated_at: "x",
});

function mockDashboard(overrides: Partial<Record<keyof typeof api.dashboard, unknown>> = {}) {
  const spies = {
    overview: vi.spyOn(api.dashboard, "overview").mockResolvedValue(OVERVIEW),
    chart: vi.spyOn(api.dashboard, "chart").mockImplementation(async (_t, _r, series) =>
      series === "calls"
        ? {
            ...CHART,
            series: "calls",
            buckets: CHART.buckets.map((b) => ({ ...b, count: 0 })),
            total: 0,
          }
        : CHART,
    ),
    systemHealth: vi.spyOn(api.dashboard, "systemHealth").mockResolvedValue(HEALTH),
    activity: vi.spyOn(api.dashboard, "activity").mockResolvedValue({
      items: [
        {
          id: "e1",
          created_at: new Date().toISOString(),
          event_type: "invitation.accepted",
          title: "Ravi joined the workspace",
          detail: "Role: agent",
          actor_name: "Ravi",
        },
      ],
      next_before: "2026-11-01T00:00:00Z",
      generated_at: "g1",
    }),
    liveCalls: vi.spyOn(api.dashboard, "liveCalls").mockResolvedValue({
      available: true,
      status: "ok",
      reason: null,
      items: [],
      generated_at: "x",
    }),
    campaigns: vi
      .spyOn(api.dashboard, "campaigns")
      .mockResolvedValue(UNAVAILABLE(13, "Campaigns are not available yet.")),
  };
  for (const [k, v] of Object.entries(overrides))
    spies[k as keyof typeof spies].mockImplementation(v as never);
  return spies;
}

describe("Control Center", () => {
  it("shows verified workspace metrics and never invents call data", async () => {
    mockDashboard();
    renderWithProviders(<ControlCenterPage />);
    expect(await screen.findByLabelText("Active members: 4")).toHaveTextContent("4");
    expect(screen.getByText("Right now")).toBeInTheDocument();
    expect(screen.getByText("+2")).toBeInTheDocument(); // 3 vs 1, absolute change only
    expect(screen.getByText("No change")).toBeInTheDocument();
    expect(
      screen.getByLabelText("Pending invitations: Not visible for your role"),
    ).toHaveTextContent("—");
    const calling = screen.getByRole("list", { name: "Calling metrics" });
    // Real zero from telephony_calls — not a dash, not invented.
    expect(within(calling).getByLabelText(/^Calls: 0/)).toHaveTextContent("0");
    expect(within(calling).getByLabelText(/^Connected: Not visible/)).toHaveTextContent("—");
    expect(
      within(calling).getByLabelText("Call cost: Available from Phase 19"),
    ).toBeInTheDocument();
    expect(screen.queryByText("%")).not.toBeInTheDocument();
  });

  it("explains each metric's definition and source", async () => {
    mockDashboard();
    const user = userEvent.setup();
    renderWithProviders(<ControlCenterPage />);
    const label = await screen.findByRole("button", { name: "Workspace activity" });
    await user.hover(label);
    expect(
      await screen.findByText(/Workspace activity definition\. Source: test\./),
    ).toBeInTheDocument();
  });

  it("requests each resource exactly once on load, scoped to the active workspace", async () => {
    const spies = mockDashboard();
    renderWithProviders(<ControlCenterPage />);
    await screen.findByLabelText("Active members: 4");
    expect(spies.overview).toHaveBeenCalledTimes(1);
    expect(spies.overview.mock.calls[0]?.[0]).toBe(makeMe().active_tenant!.id);
    expect(spies.systemHealth).toHaveBeenCalledTimes(1); // shared by header, machine and health panels
    expect(spies.activity).toHaveBeenCalledTimes(1);
    expect(spies.chart).toHaveBeenCalledTimes(2); // activity + calls series
  });

  it("changes the reporting period and refreshes everything on demand", async () => {
    const spies = mockDashboard();
    const user = userEvent.setup();
    renderWithProviders(<ControlCenterPage />);
    await screen.findByLabelText("Active members: 4");
    await user.click(screen.getByRole("radio", { name: "Last 7 days" }));
    await waitFor(() =>
      expect(spies.overview).toHaveBeenLastCalledWith(expect.any(String), "7d", expect.anything()),
    );
    expect(screen.getByRole("radio", { name: "Last 7 days" })).toHaveAttribute(
      "aria-checked",
      "true",
    );
    const before = spies.systemHealth.mock.calls.length;
    await user.click(screen.getByRole("button", { name: "Refresh dashboard" }));
    await waitFor(() => expect(spies.systemHealth.mock.calls.length).toBe(before + 1));
  });

  it("reports health truthfully, including offline and not-configured services", async () => {
    mockDashboard();
    renderWithProviders(<ControlCenterPage />);
    const panel = (await screen.findByRole("heading", { name: "System health" })).closest(
      "section",
    )!;
    const connected = await within(panel).findByRole("list", { name: "Connected services" });
    expect(within(connected).getByText("Email delivery").closest("li")).toHaveTextContent(
      "Offline",
    );
    const pending = within(panel).getByRole("list", { name: "Services not configured" });
    expect(
      within(within(pending).getByText("Telephony provider").closest("li")!).getByRole("link", {
        name: "Set up",
      }),
    ).toHaveAttribute("href", "/telephony");
    expect(screen.getByText("All connected services operational")).toBeInTheDocument();
  });

  it("shows a safe error with retry when metrics fail", async () => {
    const spies = mockDashboard({
      overview: () => Promise.reject(new ApiError("network", "The API is unreachable.")),
    });
    const user = userEvent.setup();
    renderWithProviders(<ControlCenterPage />);
    expect(await screen.findByText("Couldn’t load metrics")).toBeInTheDocument();
    spies.overview.mockResolvedValue(OVERVIEW);
    await user.click(
      within(screen.getByRole("region", { name: "Key metrics" })).getByRole("button", {
        name: "Try again",
      }),
    );
    expect(await screen.findByLabelText("Active members: 4")).toBeInTheDocument();
  });

  it("renders an accessible chart and a truthful empty calls series", async () => {
    mockDashboard();
    const user = userEvent.setup();
    renderWithProviders(<ControlCenterPage />);
    expect(
      await screen.findByText(/7 workspace events\. Busiest day: 30 Nov with 5\./),
    ).toBeInTheDocument();
    const table = screen.getByRole("table", { name: /Workspace events per day/ });
    expect(within(table).getAllByRole("row")).toHaveLength(3);
    await user.click(screen.getByRole("tab", { name: "Calls" }));
    expect(screen.getByText("No call attempts in this period.")).toBeInTheDocument();
  });

  it("lists real activity with load-more", async () => {
    const spies = mockDashboard();
    const user = userEvent.setup();
    renderWithProviders(<ControlCenterPage />);
    expect(await screen.findByText("Ravi joined the workspace")).toBeInTheDocument();
    spies.activity.mockResolvedValueOnce({
      items: [
        {
          id: "e0",
          created_at: "2026-10-31T00:00:00Z",
          event_type: "tenant.created",
          title: "Workspace created",
          detail: null,
          actor_name: null,
        },
      ],
      next_before: null,
      generated_at: "g2",
    });
    await user.click(screen.getByRole("button", { name: "Load older" }));
    expect(await screen.findByText("Workspace created")).toBeInTheDocument();
    expect(screen.getByText("Beginning of workspace history")).toBeInTheDocument();
  });

  it("shows only real live calls and no fake campaigns", async () => {
    mockDashboard();
    renderWithProviders(<ControlCenterPage />);
    expect(await screen.findByText("No calls in progress")).toBeInTheDocument();
    expect(screen.getByText("Campaign progress lives in Campaign Manager")).toBeInTheDocument();
  });

  it("lists real in-flight calls with masked numbers", async () => {
    mockDashboard({
      liveCalls: async () => ({
        available: true,
        status: "ok",
        reason: null,
        items: [
          {
            id: "c1",
            status: "ringing",
            direction: "outbound",
            destination_masked: "+91•••••••10",
            source_type: "test",
            created_at: new Date().toISOString(),
            answered_at: null,
          },
        ],
        generated_at: "x",
      }),
    });
    renderWithProviders(<ControlCenterPage />);
    const link = await screen.findByRole("link", { name: "+91•••••••10" });
    expect(link).toHaveAttribute("href", "/telephony/calls/c1");
    expect(screen.getByText("Ringing")).toBeInTheDocument();
  });

  it("offers only permitted quick actions and disables unbuilt ones with a reason", async () => {
    mockDashboard();
    renderWithProviders(<ControlCenterPage />, "online", {
      me: makeMe({
        active_tenant: {
          ...makeMe().active_tenant!,
          role: "viewer",
          role_name: "Viewer",
          permissions: ["tenant.read", "dashboard.read"],
        },
      }),
    });
    const panel = (await screen.findByRole("heading", { name: "Quick actions" })).closest(
      "section",
    )!;
    expect(
      within(panel).queryByRole("link", { name: /Invite team member/ }),
    ).not.toBeInTheDocument();
    expect(within(panel).getByRole("link", { name: /Account security/ })).toHaveAttribute(
      "href",
      "/account/security",
    );
    // Built modules are hidden (not disabled) without the permission.
    expect(within(panel).queryByRole("link", { name: /Open dialer/ })).not.toBeInTheDocument();
    expect(within(panel).queryByRole("link", { name: /Train AI Brain/ })).not.toBeInTheDocument();
    expect(within(panel).queryByRole("button")).not.toBeInTheDocument();
  });

  it("owners get the invite shortcut deep-linking to the right tab", async () => {
    mockDashboard();
    renderWithProviders(<ControlCenterPage />, "online", {
      me: makeMe({
        active_tenant: {
          ...makeMe().active_tenant!,
          permissions: ["tenant.read", "dashboard.read", "tenant.members.invite"],
        },
      }),
    });
    expect(await screen.findByRole("link", { name: /Invite team member/ })).toHaveAttribute(
      "href",
      "/workspace/settings?tab=invitations",
    );
  });
});
