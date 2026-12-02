"use client";

import { type ReactNode, useCallback } from "react";

import { MachinePanel } from "@/components/machine/machine-panel";
import { useAuth } from "@/features/auth/auth-provider";
import { useUiPreferences } from "@/features/preferences/ui-preferences-provider";
import { api } from "@/lib/api/client";
import {
  arrange,
  DASHBOARD_WIDGETS,
  type DashboardWidgetDef,
  type DashboardWidgetId,
} from "@/lib/ui-preferences";
import { cn } from "@/lib/utilities/cn";

import { ActivityChartPanel } from "./activity-chart";
import { ActivityFeedPanel } from "./activity-feed";
import { DashboardHeader } from "./dashboard-header";
import { DashboardProvider, useDashboard } from "./dashboard-context";
import { KpiGrid } from "./kpi-grid";
import { QuickActionsPanel } from "./quick-actions";
import { SystemHealthPanel } from "./system-health-panel";
import { CampaignOverviewPanel, LiveCallsPanel } from "./unavailable-panels";
import { POLL, usePolled } from "./use-polled";

/**
 * Owns every dashboard request (one per resource — no widget fetches twice).
 * All keys include the tenant ID, so data from another workspace can never be shown.
 */
function Dashboard() {
  const { tenant } = useAuth();
  const { range } = useDashboard();
  const tid = tenant?.id ?? null;
  const { prefs } = useUiPreferences();
  const layout = arrange(
    DASHBOARD_WIDGETS.map((w) => w.id),
    prefs.dashboard,
  );
  const shown = new Set<DashboardWidgetId>(layout.visible);
  // A hidden widget's request key is null, so it neither loads nor polls.
  const k = (name: string, extra = "", widget?: DashboardWidgetId) =>
    tid && (!widget || shown.has(widget)) ? `${tid}:${name}:${extra}` : null;

  const overview = usePolled(
    k("overview", range),
    useCallback((s) => api.dashboard.overview(tid!, range, { signal: s }), [tid, range]),
    POLL.overview,
  );
  const chart = usePolled(
    k("chart", range, "activity-chart"),
    useCallback(
      (s) => api.dashboard.chart(tid!, range, "workspace_activity", { signal: s }),
      [tid, range],
    ),
    POLL.chart,
  );
  const callsChart = usePolled(
    k("calls-chart", range, "activity-chart"),
    useCallback((s) => api.dashboard.chart(tid!, range, "calls", { signal: s }), [tid, range]),
    POLL.chart,
  );
  const health = usePolled(
    k("health"),
    useCallback((s) => api.dashboard.systemHealth(tid!, { signal: s }), [tid]),
    POLL.health,
  );
  const activity = usePolled(
    k("activity", "", "activity-feed"),
    useCallback((s) => api.dashboard.activity(tid!, undefined, { signal: s }), [tid]),
    POLL.activity,
  );
  const liveCalls = usePolled(
    k("live-calls", "", "live-calls"),
    useCallback((s) => api.dashboard.liveCalls(tid!, { signal: s }), [tid]),
    POLL.liveCalls,
  );
  const campaigns = usePolled(
    k("campaigns", "", "campaigns"),
    useCallback((s) => api.dashboard.campaigns(tid!, { signal: s }), [tid]),
    POLL.static,
  );

  const refreshing = [overview, chart, health, activity].some((r) => r.loading);
  const widgets: Record<DashboardWidgetId, ReactNode> = {
    kpis: (
      <KpiGrid
        overview={overview.data}
        error={overview.error}
        updatedAt={overview.updatedAt}
        stale={overview.stale}
        onRetry={overview.reload}
      />
    ),
    machine: <MachinePanel health={health.data} />,
    health: (
      <SystemHealthPanel
        health={health.data}
        error={health.error}
        updatedAt={health.updatedAt}
        stale={health.stale}
        onRetry={health.reload}
      />
    ),
    "activity-chart": (
      <ActivityChartPanel
        activity={chart.data}
        calls={callsChart.data}
        error={chart.error}
        updatedAt={chart.updatedAt}
        stale={chart.stale}
        onRetry={chart.reload}
      />
    ),
    "activity-feed": (
      <ActivityFeedPanel
        feed={activity.data}
        error={activity.error}
        updatedAt={activity.updatedAt}
        stale={activity.stale}
        onRetry={activity.reload}
      />
    ),
    "live-calls": (
      <LiveCallsPanel data={liveCalls.data} error={liveCalls.error} onRetry={liveCalls.reload} />
    ),
    campaigns: (
      <CampaignOverviewPanel
        data={campaigns.data}
        error={campaigns.error}
        onRetry={campaigns.reload}
      />
    ),
    "quick-actions": <QuickActionsPanel />,
  };
  return (
    <div className="mx-auto flex max-w-[1680px] flex-col gap-4">
      <DashboardHeader
        health={health.data}
        timezone={overview.data?.period.timezone ?? null}
        refreshing={refreshing}
        updatedAt={overview.updatedAt}
      />
      {layout.visible.length ? (
        // 12-column grid; "dense" packing back-fills gaps when the user reorders widgets.
        <div className="grid grid-flow-row-dense items-start gap-4 lg:grid-cols-2 xl:grid-cols-12">
          {layout.visible.map((id) => (
            // Widgets carry their own labelled regions; this wrapper only places them.
            <div
              key={id}
              data-widget={id}
              className={cn("min-w-0", SIZE[DASHBOARD_WIDGETS.find((w) => w.id === id)!.size])}
            >
              {widgets[id]}
            </div>
          ))}
        </div>
      ) : (
        <DashboardEmpty />
      )}
    </div>
  );
}

const SIZE: Record<DashboardWidgetDef["size"], string> = {
  full: "lg:col-span-2 xl:col-span-12",
  wide: "lg:col-span-2 xl:col-span-8",
  side: "lg:col-span-2 xl:col-span-4",
  third: "xl:col-span-4",
};

function DashboardEmpty() {
  const { setCustomizeOpen } = useUiPreferences();
  return (
    <div className="kvl-gold-frame flex flex-col items-center gap-3 rounded-[var(--radius-md)] border border-shell-border p-10 text-center">
      <p className="text-sm text-shell-text">All Control Center widgets are hidden.</p>
      <button
        type="button"
        onClick={() => setCustomizeOpen(true)}
        className="inline-flex h-11 items-center rounded-[var(--radius-sm)] border border-accent-gold/50 px-4 text-sm text-shell-text hover:bg-shell-elevated"
      >
        Customize layout
      </button>
    </div>
  );
}

export function ControlCenter() {
  return (
    <DashboardProvider>
      <Dashboard />
    </DashboardProvider>
  );
}
