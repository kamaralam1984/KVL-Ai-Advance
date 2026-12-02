"use client";

import { ScrollText } from "lucide-react";
import { useState } from "react";

import { Button, EmptyState, ErrorState, Panel, Skeleton, TableShell } from "@/components/ui";
import { useAuth } from "@/features/auth/auth-provider";
import { describeError } from "@/features/auth/schemas";
import { api } from "@/lib/api/client";
import type { TenantAuditEvent } from "@/lib/api/contracts";
import { formatDateTime } from "@/lib/utilities/format";

import { useTenantData } from "./use-tenant-data";

const LABELS: Record<string, string> = {
  "tenant.created": "Workspace created",
  "tenant.updated": "Settings changed",
  "tenant.archived": "Workspace archived",
  "tenant.suspended": "Suspended by KVL AI CALL",
  "tenant.reactivated": "Reactivated by KVL AI CALL",
  "member.invited": "Invitation sent",
  "invitation.revoked": "Invitation revoked",
  "invitation.accepted": "Invitation accepted",
  "member.role_changed": "Role changed",
  "member.suspended": "Member suspended",
  "member.reactivated": "Member reactivated",
  "member.removed": "Member removed",
  "member.left": "Member left",
  "ownership.transferred": "Ownership transferred",
};

function summary(e: TenantAuditEvent): string {
  const d = e.details;
  if (e.event_type === "member.role_changed") return `${String(d.from)} → ${String(d.to)}`;
  if (e.event_type === "tenant.updated" && d.changed && typeof d.changed === "object")
    return `Changed: ${Object.keys(d.changed).join(", ")}`;
  if (typeof d.email === "string")
    return `${d.email}${typeof d.role === "string" ? ` · ${d.role}` : ""}`;
  if (typeof d.reason === "string") return d.reason;
  if (typeof d.role === "string") return d.role;
  return "";
}

const loadAudit = (id: string) => api.tenantAudit(id);

export function AuditTab() {
  const { handleAuthError } = useAuth();
  const { data, error, reload, setData, tenantId } = useTenantData(loadAudit);
  const [moreError, setMoreError] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);

  async function more() {
    if (!data?.next_before || !tenantId) return;
    setLoadingMore(true);
    try {
      const page = await api.tenantAudit(tenantId, data.next_before);
      setData({ events: [...data.events, ...page.events], next_before: page.next_before });
    } catch (err) {
      if (!handleAuthError(err)) setMoreError(describeError(err));
    } finally {
      setLoadingMore(false);
    }
  }

  if (error)
    return (
      <Panel>
        <ErrorState title="Couldn’t load the audit log" description={error} onRetry={reload} />
      </Panel>
    );
  if (!data)
    return (
      <Panel>
        <Skeleton className="h-40" />
      </Panel>
    );
  return (
    <Panel title="Audit log" icon={<ScrollText size={16} />}>
      <TableShell
        caption="Workspace audit log"
        columns={[
          { key: "event", header: "Event" },
          { key: "by", header: "By", width: "w-[10rem]", className: "hidden sm:table-cell" },
          { key: "time", header: "Time", width: "w-[10.5rem]", className: "hidden md:table-cell" },
        ]}
        isEmpty={data.events.length === 0}
        empty={<EmptyState compact title="No audit events yet" />}
      >
        {data.events.map((e) => (
          <tr key={e.id} className="border-b border-panel-border/70 last:border-0">
            <td className="truncate px-2 py-2.5">
              <span className="font-medium">{LABELS[e.event_type] ?? e.event_type}</span>
              <span className="block truncate text-xs text-panel-muted">{summary(e)}</span>
            </td>
            <td className="hidden truncate px-2 py-2.5 text-panel-muted sm:table-cell">
              {e.actor_name ?? "System"}
            </td>
            <td className="hidden truncate px-2 py-2.5 text-panel-muted md:table-cell">
              {formatDateTime(e.created_at)}
            </td>
          </tr>
        ))}
      </TableShell>
      <div className="mt-3 flex justify-center">
        {moreError ? (
          <p role="alert" className="text-xs text-danger-ink">
            {moreError}
          </p>
        ) : null}
        {data.next_before ? (
          <Button size="sm" variant="secondary" loading={loadingMore} onClick={() => void more()}>
            Load older events
          </Button>
        ) : data.events.length ? (
          <p className="text-xs text-panel-muted">
            End of log · retained for the life of the workspace
          </p>
        ) : null}
      </div>
    </Panel>
  );
}
