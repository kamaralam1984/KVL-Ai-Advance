"use client";

import { RefreshCw } from "lucide-react";
import type { ReactNode } from "react";

import { Breadcrumb, Button, StatusIndicator } from "@/components/ui";
import { useAuth } from "@/features/auth/auth-provider";
import type { DashboardRange, SystemHealth } from "@/lib/api/contracts";
import { cn } from "@/lib/utilities/cn";

import { useDashboard } from "./dashboard-context";
import { formatClock, RANGE_LABEL } from "./format";
import { HEALTH_LED } from "./health-status";

const SUMMARY: Record<SystemHealth["overall"], string> = {
  operational: "All connected services operational",
  degraded: "Some services degraded",
  offline: "A service is offline",
  unknown: "Service status unknown",
  not_configured: "No services connected",
};

export function DashboardHeader({
  health,
  timezone,
  refreshing,
  updatedAt,
  layoutControls,
}: {
  health: SystemHealth | null;
  timezone: string | null;
  refreshing: boolean;
  updatedAt: Date | null;
  /** Edit layout / auto-arrange buttons. */
  layoutControls?: ReactNode;
}) {
  const { tenant } = useAuth();
  const { range, setRange, refreshAll } = useDashboard();
  return (
    <header className="flex flex-col gap-3 lg:flex-row lg:items-end lg:justify-between">
      <div className="min-w-0">
        <Breadcrumb
          items={[
            { label: tenant?.name ?? "Workspace", href: "/control-center" },
            { label: "Control Center" },
          ]}
        />
        <h1 className="kvl-nameplate mt-1 text-2xl font-bold tracking-tight">Control Center</h1>
        <div className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px] text-shell-muted">
          {health ? (
            <StatusIndicator
              state={HEALTH_LED[health.overall]}
              label={SUMMARY[health.overall]}
              pulse={health.overall === "operational"}
              labelClassName="text-[13px] text-shell-text"
            />
          ) : (
            <StatusIndicator
              state="checking"
              label="Checking services…"
              labelClassName="text-[13px]"
            />
          )}
          {timezone ? <span>Times in {timezone.replaceAll("_", " ")}</span> : null}
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {layoutControls}
        <div
          role="radiogroup"
          aria-label="Reporting period"
          className="inline-flex rounded-[var(--radius-sm)] border border-shell-border bg-shell-surface p-0.5"
        >
          {(Object.keys(RANGE_LABEL) as DashboardRange[]).map((r) => (
            <button
              key={r}
              type="button"
              role="radio"
              aria-checked={range === r}
              onClick={() => setRange(r)}
              className={cn(
                "h-8 rounded-[calc(var(--radius-sm)-2px)] px-3 text-[13px] whitespace-nowrap transition-colors",
                range === r
                  ? "kvl-key kvl-key-gold font-semibold"
                  : "text-shell-muted hover:text-shell-text",
              )}
            >
              {RANGE_LABEL[r]}
            </button>
          ))}
        </div>
        <Button
          tone="shell"
          variant="secondary"
          size="sm"
          className="h-9"
          onClick={refreshAll}
          aria-label="Refresh dashboard"
          leadingIcon={
            <RefreshCw
              size={14}
              aria-hidden="true"
              className={cn(refreshing && "motion-safe:animate-spin")}
            />
          }
        >
          {updatedAt ? <span className="tabular">{formatClock(updatedAt)}</span> : "Refresh"}
        </Button>
      </div>
    </header>
  );
}
