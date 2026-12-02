"use client";

import { Server } from "lucide-react";
import Link from "next/link";

import { ErrorState, Panel, Skeleton, StatusIndicator } from "@/components/ui";
import type { SystemHealth } from "@/lib/api/contracts";
import { cn } from "@/lib/utilities/cn";

import { formatClock } from "./format";
import { HEALTH_LABEL, HEALTH_LED, HEALTH_TEXT } from "./health-status";
import { UpdatedAt } from "./widget-meta";

export function SystemHealthPanel({
  health,
  error,
  updatedAt,
  stale,
  onRetry,
}: {
  health: SystemHealth | null;
  error: string | null;
  updatedAt: Date | null;
  stale: boolean;
  onRetry: () => void;
}) {
  const connected = health?.items.filter((i) => i.status !== "not_configured") ?? [];
  const pending = health?.items.filter((i) => i.status === "not_configured") ?? [];
  return (
    <Panel
      finish="gold"
      title="System health"
      icon={<Server size={16} />}
      actions={<UpdatedAt at={updatedAt} stale={stale} />}
    >
      {error && !health ? (
        <ErrorState
          title="Status unavailable"
          description={`${error} Service health is unknown.`}
          onRetry={onRetry}
          className="py-6"
        />
      ) : !health ? (
        <div className="flex flex-col gap-2" aria-busy="true">
          {Array.from({ length: 4 }, (_, i) => (
            <Skeleton key={i} className="h-6" />
          ))}
        </div>
      ) : (
        <div className="flex flex-col gap-3">
          <ul
            aria-label="Connected services"
            className="flex flex-col divide-y divide-panel-border/70"
          >
            {connected.map((i) => (
              <li key={i.key} className="flex items-start justify-between gap-3 py-2 first:pt-0">
                <div className="min-w-0">
                  <p className="text-[13.5px] font-medium">{i.label}</p>
                  <p className="text-xs text-panel-muted">
                    {i.detail}
                    {i.checked_at ? <> · checked {formatClock(new Date(i.checked_at))}</> : null}
                  </p>
                </div>
                <StatusIndicator
                  state={HEALTH_LED[i.status]}
                  label={HEALTH_LABEL[i.status]}
                  pulse={i.status === "operational"}
                  labelClassName={cn(
                    "text-xs font-medium whitespace-nowrap",
                    HEALTH_TEXT[i.status],
                  )}
                />
              </li>
            ))}
          </ul>
          <div>
            <p className="mb-1.5 text-[11px] font-medium tracking-wide text-panel-muted uppercase">
              Not connected yet
            </p>
            <ul
              aria-label="Services not configured"
              className="grid grid-cols-1 gap-x-4 gap-y-1 sm:grid-cols-2 xl:grid-cols-1 2xl:grid-cols-2"
            >
              {pending.map((i) => (
                <li key={i.key} className="flex items-center justify-between gap-2 text-[12.5px]">
                  <span className="truncate text-panel-muted" title={i.detail}>
                    {i.label}
                  </span>
                  {i.available_in_phase ? (
                    <span className="shrink-0 font-mono text-[11px] text-panel-muted">
                      Not connected
                    </span>
                  ) : i.key === "telephony" ? (
                    <Link
                      href="/telephony"
                      className="shrink-0 text-[11.5px] font-medium text-primary-ink hover:underline"
                    >
                      Set up
                    </Link>
                  ) : null}
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </Panel>
  );
}
