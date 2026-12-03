"use client";

import { ArrowDown, ArrowUp, Check, EyeOff, LayoutGrid, Plus, Wand2 } from "lucide-react";
import { type ReactNode, useCallback, useState } from "react";

import { MachinePanel } from "@/components/machine/machine-panel";
import { Button, PanelLayoutScope } from "@/components/ui";
import { useAuth } from "@/features/auth/auth-provider";
import {
  SizePicker,
  useAutoArrangeDashboard,
  widgetSize,
} from "@/features/preferences/dashboard-layout";
import { useUiPreferences } from "@/features/preferences/ui-preferences-provider";
import { api } from "@/lib/api/client";
import {
  arrange,
  DASHBOARD_WIDGETS,
  type DashboardWidgetId,
  moveItem,
  packRows,
  SIZE_SPAN,
  toggleIn,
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
  const { prefs, update } = useUiPreferences();
  const [editing, setEditing] = useState(false);
  const autoArrange = useAutoArrangeDashboard();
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
  // Gap-free grid: rows are packed in JS for both multi-column breakpoints, and the
  // last widget in a row widens to fill it, so no cell is ever left empty.
  const spans = layout.visible.map((id) => ({
    key: id,
    span: SIZE_SPAN[widgetSize(prefs.dashboard.sizes, id)],
  }));
  const packed = packRows(spans, 12);
  const xl = new Map(packed.map((p) => [p.key, p.span]));
  // In a row with one main widget (e.g. 8 + 4), the main widget sets the row height and
  // its side partners fit that height, scrolling inside if needed: no empty plate below a
  // short main widget. Rows of equal widths simply stretch to the tallest.
  const fitted = new Set<string>();
  for (const row of new Set(packed.map((p) => p.row))) {
    const items = packed.filter((p) => p.row === row);
    const widest = Math.max(...items.map((i) => i.span));
    const anchors = items.filter((i) => i.span === widest);
    if (items.length > 1 && anchors.length === 1) {
      items.filter((i) => i !== anchors[0]).forEach((i) => fitted.add(i.key));
    }
  }
  const lg = new Map(
    packRows(
      spans.map((s) => ({ key: s.key, span: s.span >= 8 ? 2 : 1 })),
      2,
    ).map((p) => [p.key, p.span]),
  );
  const move = (id: DashboardWidgetId, dir: -1 | 1) => {
    const from = layout.all.indexOf(id);
    // Step over hidden widgets so every press visibly moves the widget.
    let to = from + dir;
    while (to >= 0 && to < layout.all.length && layout.hidden.includes(layout.all[to]!)) to += dir;
    if (to < 0 || to >= layout.all.length) return;
    update((p) => ({ ...p, dashboard: { ...p.dashboard, order: moveItem(layout.all, from, to) } }));
  };
  const setHidden = (id: DashboardWidgetId, hide: boolean) =>
    update((p) => ({
      ...p,
      dashboard: {
        ...p.dashboard,
        order: layout.all,
        hidden: toggleIn(p.dashboard.hidden, id, hide),
      },
    }));

  return (
    <div className="flex w-full flex-col gap-4">
      <DashboardHeader
        health={health.data}
        timezone={overview.data?.period.timezone ?? null}
        refreshing={refreshing}
        updatedAt={overview.updatedAt}
        layoutControls={
          <>
            <Button
              tone="shell"
              variant="secondary"
              size="sm"
              className="h-9"
              leadingIcon={<Wand2 size={14} aria-hidden="true" />}
              onClick={autoArrange}
            >
              Auto-arrange
            </Button>
            <Button
              tone="shell"
              variant={editing ? "primary" : "secondary"}
              size="sm"
              className="h-9"
              aria-pressed={editing}
              leadingIcon={
                editing ? (
                  <Check size={14} aria-hidden="true" />
                ) : (
                  <LayoutGrid size={14} aria-hidden="true" />
                )
              }
              onClick={() => setEditing((e) => !e)}
            >
              {editing ? "Done" : "Edit layout"}
            </Button>
          </>
        }
      />
      {editing && layout.hidden.length ? (
        <div
          role="region"
          aria-label="Hidden widgets"
          className="flex flex-wrap items-center gap-2 rounded-[var(--radius-md)] border border-dashed border-accent-gold/50 px-3 py-2 text-[13px] text-shell-muted"
        >
          Hidden:
          {layout.hidden.map((id) => (
            <button
              key={id}
              type="button"
              onClick={() => setHidden(id, false)}
              className="inline-flex min-h-11 items-center gap-1.5 rounded-[var(--radius-sm)] border border-shell-border px-3 text-shell-text hover:bg-shell-elevated focus-visible:outline-2 focus-visible:outline-accent-gold"
            >
              <Plus size={14} aria-hidden="true" />
              {DASHBOARD_WIDGETS.find((w) => w.id === id)!.label}
            </button>
          ))}
        </div>
      ) : null}
      {layout.visible.length ? (
        // Widgets have their own layout here; page-panel menus are turned off inside.
        <PanelLayoutScope off>
          <div className="grid gap-4 lg:grid-cols-2 xl:grid-cols-12">
            {layout.visible.map((id, i) => {
              const def = DASHBOARD_WIDGETS.find((w) => w.id === id)!;
              return (
                // Widgets carry their own labelled regions; this wrapper places and stretches
                // them so every widget in a row has the same height.
                <div
                  key={id}
                  data-widget={id}
                  className={cn(
                    "flex min-w-0 flex-col gap-2 [&>:last-child]:flex-1",
                    LG_SPAN[lg.get(id) ?? 2],
                    XL_SPAN[xl.get(id) ?? 12],
                    !editing &&
                      fitted.has(id) &&
                      // Frame and title stay put; only the panel's screen scrolls.
                      "xl:relative xl:min-h-72 xl:[&>:last-child]:absolute xl:[&>:last-child]:inset-0 xl:[&>:last-child]:overflow-hidden xl:[&_.kvl-metal-screen]:min-h-0 xl:[&_.kvl-metal-screen]:overflow-y-auto",
                    editing &&
                      "rounded-[var(--radius-md)] outline-1 outline-offset-4 outline-accent-gold/40 outline-dashed",
                  )}
                >
                  {editing ? (
                    <div
                      role="toolbar"
                      aria-label={`${def.label} layout`}
                      className="flex items-center gap-1 rounded-[var(--radius-sm)] border border-shell-border bg-shell-surface px-2 py-0.5 text-[12.5px] text-shell-text"
                    >
                      <span className="min-w-0 flex-1 truncate font-medium" title={def.label}>
                        {def.label}
                      </span>
                      <SizePicker
                        label={def.label}
                        value={widgetSize(prefs.dashboard.sizes, id)}
                        onChange={(size) =>
                          update((p) => ({
                            ...p,
                            dashboard: {
                              ...p.dashboard,
                              sizes: { ...p.dashboard.sizes, [id]: size },
                            },
                          }))
                        }
                      />
                      <EditButton
                        label={`Move ${def.label} earlier`}
                        disabled={i === 0}
                        onClick={() => move(id, -1)}
                      >
                        <ArrowUp size={15} />
                      </EditButton>
                      <EditButton
                        label={`Move ${def.label} later`}
                        disabled={i === layout.visible.length - 1}
                        onClick={() => move(id, 1)}
                      >
                        <ArrowDown size={15} />
                      </EditButton>
                      <EditButton
                        label={`Hide ${def.label}`}
                        disabled={layout.visible.length === 1}
                        onClick={() => setHidden(id, true)}
                      >
                        <EyeOff size={15} />
                      </EditButton>
                    </div>
                  ) : null}
                  {widgets[id]}
                </div>
              );
            })}
          </div>
        </PanelLayoutScope>
      ) : (
        <DashboardEmpty />
      )}
    </div>
  );
}

function EditButton({
  label,
  disabled,
  onClick,
  children,
}: {
  label: string;
  disabled?: boolean;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      disabled={disabled}
      onClick={onClick}
      className="inline-flex size-11 items-center justify-center rounded-[var(--radius-sm)] text-shell-muted hover:bg-shell-elevated hover:text-shell-text focus-visible:outline-2 focus-visible:outline-accent-gold disabled:cursor-not-allowed disabled:opacity-40"
    >
      <span aria-hidden="true">{children}</span>
    </button>
  );
}

// Static class lists so Tailwind can see every span it needs.
const LG_SPAN: Record<number, string> = { 1: "lg:col-span-1", 2: "lg:col-span-2" };
const XL_SPAN: Record<number, string> = {
  1: "xl:col-span-1",
  2: "xl:col-span-2",
  3: "xl:col-span-3",
  4: "xl:col-span-4",
  5: "xl:col-span-5",
  6: "xl:col-span-6",
  7: "xl:col-span-7",
  8: "xl:col-span-8",
  9: "xl:col-span-9",
  10: "xl:col-span-10",
  11: "xl:col-span-11",
  12: "xl:col-span-12",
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
