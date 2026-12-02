"use client";

import { Megaphone, Radio } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { Badge, ErrorState, Panel, Skeleton, TableShell } from "@/components/ui";

import { CallStatusChip } from "@/features/telephony/chips";
import type { LiveCalls, UnavailableWidget } from "@/lib/api/contracts";

function Unavailable({
  data,
  error,
  onRetry,
  children,
}: {
  data: UnavailableWidget | null;
  error: string | null;
  onRetry: () => void;
  children: ReactNode;
}) {
  if (error && !data)
    return (
      <ErrorState title="Couldn’t load" description={error} onRetry={onRetry} className="py-6" />
    );
  if (!data) return <Skeleton className="h-28" />;
  return (
    <>
      {children}
      <p className="mt-3 text-[13px] text-panel-muted">{data.reason}</p>
    </>
  );
}

/** Real, non-terminal calls from telephony_calls. Nothing is simulated. */
export function LiveCallsPanel(props: {
  data: LiveCalls | null;
  error: string | null;
  onRetry: () => void;
}) {
  const { data, error, onRetry } = props;
  return (
    <Panel
      title="Live calls"
      icon={<Radio size={16} />}
      actions={
        data?.status === "ok" ? (
          <Link href="/telephony/calls" className="text-[13px] text-primary-ink hover:underline">
            All calls
          </Link>
        ) : null
      }
    >
      {error && !data ? (
        <ErrorState title="Couldn’t load" description={error} onRetry={onRetry} className="py-6" />
      ) : !data ? (
        <Skeleton className="h-28" />
      ) : data.status === "restricted" ? (
        <p className="py-6 text-center text-[13px] text-panel-muted">{data.reason}</p>
      ) : (
        <TableShell
          caption="Live calls"
          columns={[
            { key: "to", header: "To" },
            { key: "source", header: "Source", className: "hidden sm:table-cell" },
            { key: "status", header: "Status", width: "w-[8.5rem]" },
            { key: "started", header: "Started", width: "w-[6rem]", align: "right" },
          ]}
          isEmpty={data.items.length === 0}
          empty={<p className="px-2 py-6 text-center text-sm font-medium">No calls in progress</p>}
        >
          {data.items.map((c) => (
            <tr key={c.id} className="border-b border-panel-border last:border-0">
              <td className="truncate px-2 py-2">
                <Link href={`/telephony/calls/${c.id}`} className="tabular hover:text-primary-ink">
                  {c.destination_masked}
                </Link>
              </td>
              <td className="hidden px-2 py-2 capitalize sm:table-cell">{c.source_type}</td>
              <td className="px-2 py-2">
                <CallStatusChip status={c.status} />
              </td>
              <td className="px-2 py-2 text-right tabular text-panel-muted">
                {new Date(c.created_at).toLocaleTimeString([], {
                  hour: "2-digit",
                  minute: "2-digit",
                })}
              </td>
            </tr>
          ))}
        </TableShell>
      )}
    </Panel>
  );
}

export function CampaignOverviewPanel(props: {
  data: UnavailableWidget | null;
  error: string | null;
  onRetry: () => void;
}) {
  return (
    <Panel
      title="Campaigns"
      icon={<Megaphone size={16} />}
      actions={
        <Link href="/campaigns" className="text-xs font-medium text-primary-ink hover:underline">
          Campaign Manager
        </Link>
      }
    >
      <Unavailable {...props}>
        <div className="flex flex-col items-center gap-1 rounded-[var(--radius-sm)] border border-dashed border-panel-border px-4 py-6 text-center">
          <p className="text-sm font-medium">Campaign progress lives in Campaign Manager</p>
          <p className="text-xs text-panel-muted">Progress is never simulated.</p>
        </div>
      </Unavailable>
    </Panel>
  );
}
