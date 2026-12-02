"use client";

import {
  Activity,
  CalendarCheck,
  CheckCircle2,
  Coins,
  Contact,
  Lock,
  MailPlus,
  PhoneCall,
  Sparkles,
  UserPlus,
  Users,
  type LucideIcon,
} from "lucide-react";

import { ErrorState, Skeleton, Tooltip } from "@/components/ui";
import type { Metric, Overview } from "@/lib/api/contracts";
import { cn } from "@/lib/utilities/cn";

import { formatNumber, RANGE_LABEL } from "./format";
import { UpdatedAt } from "./widget-meta";

const ICONS: Record<string, { icon: LucideIcon; tile: string }> = {
  calls_initiated: { icon: PhoneCall, tile: "bg-[#a86f12]" },
  calls_connected: { icon: CheckCircle2, tile: "bg-[#0e6a3d]" },
  leads_interested: { icon: Sparkles, tile: "bg-[#6a4fd8]" },
  appointments_booked: { icon: CalendarCheck, tile: "bg-[#145ca5]" },
  call_cost: { icon: Coins, tile: "bg-[#7f4a00]" },
  members_active: { icon: Users, tile: "bg-[#0f766e]" },
  members_joined: { icon: UserPlus, tile: "bg-[#0f766e]" },
  invitations_pending: { icon: MailPlus, tile: "bg-[#0f766e]" },
  workspace_activity: { icon: Activity, tile: "bg-[#0f766e]" },
  leads_active: { icon: Contact, tile: "bg-[#a86f12]" },
  leads_new: { icon: UserPlus, tile: "bg-[#a86f12]" },
};

function Trend({ m }: { m: Metric }) {
  if (m.value === null || m.previous_value === null) return null;
  const diff = m.value - m.previous_value;
  // Absolute change only: a percentage against a zero/small base would mislead.
  const text = diff === 0 ? "No change" : `${diff > 0 ? "+" : "−"}${formatNumber(Math.abs(diff))}`;
  return (
    <span
      className={cn(
        "tabular",
        diff > 0 ? "text-success-ink" : diff < 0 ? "text-danger-ink" : "text-panel-muted",
      )}
    >
      {text} <span className="text-panel-muted">vs previous period</span>
    </span>
  );
}

const CALLING_KEYS = new Set([
  "calls_initiated",
  "calls_connected",
  "leads_interested",
  "appointments_booked",
  "call_cost",
]);

function KpiCard({ m, period }: { m: Metric; period: string }) {
  const { icon: Icon, tile } = ICONS[m.key] ?? { icon: Activity, tile: "bg-idle" };
  const muted = m.status !== "ok";
  const value = m.status === "ok" && m.value !== null ? formatNumber(m.value) : "—";
  const caption =
    m.status === "unavailable"
      ? m.available_in_phase
        ? `Available from Phase ${m.available_in_phase}`
        : "Not tracked yet"
      : m.status === "restricted"
        ? "Not visible for your role"
        : null;
  const pointInTime = m.previous_value === null && m.status === "ok";
  return (
    <li
      className={cn(
        "flex min-w-0 items-start gap-3 rounded-[var(--radius-lg)] border bg-panel-surface p-3 text-panel-text shadow-[var(--shadow-panel)]",
        muted ? "border-dashed border-panel-border" : "border-panel-border",
      )}
    >
      <span
        aria-hidden="true"
        className={cn(
          "inline-flex size-9 shrink-0 items-center justify-center rounded-[var(--radius-md)] text-white",
          muted ? "bg-panel-sunken text-panel-muted" : tile,
        )}
      >
        {m.status === "restricted" ? <Lock size={16} /> : <Icon size={17} strokeWidth={2} />}
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-1">
          <Tooltip content={`${m.definition} Source: ${m.source}.`}>
            <button
              type="button"
              className="truncate text-left text-[13px] text-panel-muted underline decoration-dotted underline-offset-2"
            >
              {m.label}
            </button>
          </Tooltip>
        </div>
        <p
          className={cn("text-xl leading-tight font-semibold tabular", muted && "text-panel-muted")}
          aria-label={`${m.label}: ${m.status === "ok" ? value : caption}`}
        >
          {value}
        </p>
        <p className="truncate text-[11px] text-panel-muted">
          {caption ??
            (m.previous_value !== null ? <Trend m={m} /> : pointInTime ? "Right now" : period)}
        </p>
      </div>
    </li>
  );
}

export function KpiGrid({
  overview,
  error,
  updatedAt,
  stale,
  onRetry,
}: {
  overview: Overview | null;
  error: string | null;
  updatedAt: Date | null;
  stale: boolean;
  onRetry: () => void;
}) {
  if (error && !overview) {
    return (
      <section
        aria-label="Key metrics"
        className="kvl-plate rounded-[var(--radius-lg)] border border-panel-border bg-panel-surface"
      >
        <ErrorState
          title="Couldn’t load metrics"
          description={error}
          onRetry={onRetry}
          className="py-6"
        />
      </section>
    );
  }
  // Grouped by what they measure (not by availability), so a metric keeps its place once live.
  const live = overview?.kpis.filter((k) => !CALLING_KEYS.has(k.key)) ?? [];
  const calling = overview?.kpis.filter((k) => CALLING_KEYS.has(k.key)) ?? [];
  const period = overview ? RANGE_LABEL[overview.period.range] : "";
  return (
    <section aria-labelledby="kpi-title" className="flex flex-col gap-3">
      <div className="flex items-center justify-between gap-2">
        <h2 id="kpi-title" className="text-sm font-semibold text-shell-text">
          Key metrics <span className="font-normal text-shell-muted">· {period || "loading"}</span>
        </h2>
        <UpdatedAt at={updatedAt} stale={stale} surface="shell" />
      </div>
      {!overview ? (
        <ul className="grid grid-cols-2 gap-3 lg:grid-cols-4" aria-busy="true">
          {Array.from({ length: 4 }, (_, i) => (
            <li key={i}>
              <Skeleton className="h-[74px] rounded-[var(--radius-lg)]" />
            </li>
          ))}
        </ul>
      ) : (
        <>
          <ul
            aria-label="Workspace metrics"
            className="grid grid-cols-2 gap-3 lg:grid-cols-3 2xl:grid-cols-6"
          >
            {live.map((m) => (
              <KpiCard key={m.key} m={m} period={period} />
            ))}
          </ul>
          <ul
            aria-label="Calling metrics"
            className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5"
          >
            {calling.map((m) => (
              <KpiCard key={m.key} m={m} period={period} />
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
