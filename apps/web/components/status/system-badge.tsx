"use client";

import { StatusIndicator, type StatusState } from "@/components/ui";
import { useSystemStatus, type SystemState } from "@/features/system-status/system-status-provider";

export const SYSTEM_TO_LED: Record<SystemState, StatusState> = {
  checking: "checking",
  online: "online",
  degraded: "degraded",
  offline: "offline",
};

export const SYSTEM_LABEL: Record<SystemState, string> = {
  checking: "Checking API…",
  online: "API online",
  degraded: "API degraded",
  offline: "API offline",
};

/** Compact, real API-health status. Backed by /health + /ready polling. */
export function SystemFooterCard() {
  const { state, version, lastChecked } = useSystemStatus();
  return (
    <div className="rounded-[var(--radius-md)] border border-shell-border bg-shell-bg/60 p-3 text-xs">
      <StatusIndicator
        state={SYSTEM_TO_LED[state]}
        label={SYSTEM_LABEL[state]}
        pulse={state === "online"}
        labelClassName="text-[13px] font-semibold text-shell-text"
      />
      <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-shell-muted">
        <dt>Version</dt>
        <dd className="truncate text-right font-mono text-shell-text/85">
          {version?.version ?? "—"}
        </dd>
        <dt>Env</dt>
        <dd className="truncate text-right font-mono text-shell-text/85">
          {version?.environment ?? "—"}
        </dd>
        <dt>Checked</dt>
        <dd className="text-right font-mono text-shell-text/85 tabular">
          {lastChecked
            ? lastChecked.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
            : "—"}
        </dd>
      </dl>
    </div>
  );
}
