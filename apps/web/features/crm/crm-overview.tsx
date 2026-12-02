"use client";

import { Upload, UserPlus } from "lucide-react";
import Link from "next/link";
import { useCallback } from "react";

import { ErrorState, Panel, Skeleton } from "@/components/ui";
import { useAuth } from "@/features/auth/auth-provider";
import { formatNumber } from "@/features/dashboard/format";
import { LEAD_STATUSES } from "@/lib/api/contracts";

import { STATUS_LABEL } from "./labels";
import { useCrm } from "./use-crm";
import { useResource } from "./use-resource";

export function CrmOverview() {
  const { canTenant } = useAuth();
  const { tid, crm } = useCrm();
  const ov = useResource(
    tid && `${tid}:crm-overview`,
    useCallback((s: AbortSignal) => crm!.overview({ signal: s }), [crm]),
  );
  if (ov.error)
    return (
      <Panel>
        <ErrorState title="Couldn’t load CRM overview" description={ov.error} onRetry={ov.reload} />
      </Panel>
    );
  if (!ov.data) return <Skeleton className="h-64 rounded-[var(--radius-lg)]" />;
  const d = ov.data;
  const max = Math.max(1, ...Object.values(d.by_status));
  const tiles: [string, number, string][] = [
    ["Active leads", d.total, "/crm/leads"],
    ["Assigned to me", d.assigned_to_me, "/crm/leads?assigned=me"],
    ["Unassigned", d.unassigned, "/crm/leads?assigned=unassigned"],
    ["Follow-ups due", d.follow_ups_due, "/crm/leads?next_action=overdue"],
    ["New (7 days)", d.new_last_7_days, "/crm/leads?sort=created_at&direction=desc"],
    ["Consent recorded", d.eligible, "/crm/leads?eligibility=eligible"],
    ["Do not contact", d.do_not_contact, "/crm/leads?eligibility=restricted"],
    ["Archived", d.archived, "/crm/leads?archived=archived"],
  ];
  return (
    <div className="flex flex-col gap-4">
      <ul className="grid grid-cols-2 gap-3 md:grid-cols-4" aria-label="CRM summary">
        {tiles.map(([label, value, href]) => (
          <li key={label}>
            <Link
              href={href}
              className="block kvl-plate rounded-[var(--radius-lg)] border border-panel-border bg-panel-surface p-3 text-panel-text shadow-[var(--shadow-panel)] hover:border-primary/50"
            >
              <span className="block text-[13px] text-panel-muted">{label}</span>
              <span className="text-xl font-semibold tabular">{formatNumber(value)}</span>
            </Link>
          </li>
        ))}
      </ul>
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <Panel title="Pipeline">
          <ul className="flex flex-col gap-2" aria-label="Leads by status">
            {LEAD_STATUSES.map((s) => (
              <li key={s}>
                <Link
                  href={`/crm/leads?status=${s}`}
                  className="grid grid-cols-[9.5rem_minmax(0,1fr)_3rem] items-center gap-3 text-sm hover:text-primary-ink"
                >
                  <span>{STATUS_LABEL[s]}</span>
                  <span className="h-2 rounded-full bg-panel-sunken" aria-hidden="true">
                    <span
                      className="block h-2 rounded-full bg-secondary motion-safe:transition-[width]"
                      style={{ width: `${((d.by_status[s] ?? 0) / max) * 100}%` }}
                    />
                  </span>
                  <span className="text-right tabular">{d.by_status[s] ?? 0}</span>
                </Link>
              </li>
            ))}
          </ul>
        </Panel>
        <Panel title="Get started">
          <div className="flex flex-col gap-2">
            {canTenant("crm.leads.create") ? (
              <Link
                href="/crm/leads/new"
                className="flex items-center gap-2 rounded-[var(--radius-sm)] border border-panel-border px-3 py-2 text-sm font-medium hover:border-primary/50"
              >
                <UserPlus size={16} aria-hidden="true" className="text-primary" />
                Add a lead
              </Link>
            ) : null}
            {canTenant("crm.leads.import") ? (
              <Link
                href="/crm/import"
                className="flex items-center gap-2 rounded-[var(--radius-sm)] border border-panel-border px-3 py-2 text-sm font-medium hover:border-primary/50"
              >
                <Upload size={16} aria-hidden="true" className="text-primary" />
                Import CSV / Excel
              </Link>
            ) : null}
            <p className="text-xs text-panel-muted">
              Call leads one at a time from the Dialer; every call is checked for consent and
              do-not-contact first. Campaign calling runs through Campaign Manager and the auto
              dialer.
            </p>
          </div>
        </Panel>
      </div>
    </div>
  );
}
