"use client";

import { useCallback } from "react";

import { MachinePanel } from "@/components/machine/machine-panel";
import { useAuth } from "@/features/auth/auth-provider";
import { api } from "@/lib/api/client";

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
  const k = (name: string, extra = "") => (tid ? `${tid}:${name}:${extra}` : null);

  const overview = usePolled(
    k("overview", range),
    useCallback((s) => api.dashboard.overview(tid!, range, { signal: s }), [tid, range]),
    POLL.overview,
  );
  const chart = usePolled(
    k("chart", range),
    useCallback(
      (s) => api.dashboard.chart(tid!, range, "workspace_activity", { signal: s }),
      [tid, range],
    ),
    POLL.chart,
  );
  const callsChart = usePolled(
    k("calls-chart", range),
    useCallback((s) => api.dashboard.chart(tid!, range, "calls", { signal: s }), [tid, range]),
    POLL.chart,
  );
  const health = usePolled(
    k("health"),
    useCallback((s) => api.dashboard.systemHealth(tid!, { signal: s }), [tid]),
    POLL.health,
  );
  const activity = usePolled(
    k("activity"),
    useCallback((s) => api.dashboard.activity(tid!, undefined, { signal: s }), [tid]),
    POLL.activity,
  );
  const liveCalls = usePolled(
    k("live-calls"),
    useCallback((s) => api.dashboard.liveCalls(tid!, { signal: s }), [tid]),
    POLL.liveCalls,
  );
  const campaigns = usePolled(
    k("campaigns"),
    useCallback((s) => api.dashboard.campaigns(tid!, { signal: s }), [tid]),
    POLL.static,
  );

  const refreshing = [overview, chart, health, activity].some((r) => r.loading);
  return (
    <div className="mx-auto flex max-w-[1680px] flex-col gap-4">
      <DashboardHeader
        health={health.data}
        timezone={overview.data?.period.timezone ?? null}
        refreshing={refreshing}
        updatedAt={overview.updatedAt}
      />
      <KpiGrid
        overview={overview.data}
        error={overview.error}
        updatedAt={overview.updatedAt}
        stale={overview.stale}
        onRetry={overview.reload}
      />
      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_23rem]">
        <MachinePanel health={health.data} />
        <SystemHealthPanel
          health={health.data}
          error={health.error}
          updatedAt={health.updatedAt}
          stale={health.stale}
          onRetry={health.reload}
        />
      </div>
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_23rem]">
        <ActivityChartPanel
          activity={chart.data}
          calls={callsChart.data}
          error={chart.error}
          updatedAt={chart.updatedAt}
          stale={chart.stale}
          onRetry={chart.reload}
        />
        <ActivityFeedPanel
          feed={activity.data}
          error={activity.error}
          updatedAt={activity.updatedAt}
          stale={activity.stale}
          onRetry={activity.reload}
        />
      </div>
      <div className="grid gap-4 lg:grid-cols-2 2xl:grid-cols-3">
        <LiveCallsPanel data={liveCalls.data} error={liveCalls.error} onRetry={liveCalls.reload} />
        <CampaignOverviewPanel
          data={campaigns.data}
          error={campaigns.error}
          onRetry={campaigns.reload}
        />
        <div className="lg:col-span-2 2xl:col-span-1">
          <QuickActionsPanel />
        </div>
      </div>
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
