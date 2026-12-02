"use client";

import { ChevronLeft, ChevronRight, NotebookPen, PhoneForwarded } from "lucide-react";
import { useCallback, useMemo, useState } from "react";

import {
  Badge,
  Button,
  Dialog,
  EmptyState,
  ErrorState,
  IconButton,
  Input,
  Select,
  Skeleton,
} from "@/components/ui";
import { useResource } from "@/features/crm/use-resource";
import { relativeTime } from "@/features/dashboard/format";
import { useVisiblePoll } from "@/features/telephony/use-visible-poll";
import type { DialerCall } from "@/lib/api/contracts";

import { CallWrapUp } from "./call-wrap-up";
import {
  CALL_STATUS_LABEL,
  CALL_STATUS_TONE,
  CHANNEL_LABEL,
  DISPOSITION_LABEL,
  formatDuration,
} from "./labels";
import { useDialer } from "./use-dialer";

const PAGE_SIZE = 10;
const STATUS_OPTIONS = [
  ["", "All statuses"],
  ["active", "In progress"],
  ["completed", "Completed"],
  ["no_answer", "No answer"],
  ["busy", "Busy"],
  ["failed", "Failed"],
  ["cancelled", "Cancelled"],
  ["unknown", "Needs check"],
] as const;

/** Server-filtered, paginated manual-call history. Redial only fills the dialer — the
 * call is placed (and re-checked by the API) when the user presses Call. */
export function RecentCalls({
  onRedial,
  refreshKey,
  defaultZone,
}: {
  onRedial: (call: DialerCall) => void;
  refreshKey: number;
  defaultZone: string;
}) {
  const { tid, dialer, can } = useDialer();
  const [status, setStatus] = useState("");
  const [owner, setOwner] = useState(can.allCalls ? "all" : "me");
  const [q, setQ] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<string | null>(null);

  const query = useMemo(() => {
    const p = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) });
    if (status) p.set("status", status);
    if (owner) p.set("owner", owner);
    if (q.trim().length >= 3) p.set("q", q.trim());
    if (from) p.set("date_from", from);
    if (to) p.set("date_to", to);
    return p;
  }, [status, owner, q, from, to, page]);
  const calls = useResource(
    tid && can.recent ? `${tid}:dialer-calls:${query.toString()}:${refreshKey}` : null,
    useCallback((s: AbortSignal) => dialer!.calls(query, { signal: s }), [dialer, query]),
  );
  useVisiblePoll(calls.reload, 30_000);
  const pages = calls.data ? Math.max(1, Math.ceil(calls.data.total / PAGE_SIZE)) : 1;
  const reset =
    <T,>(set: (v: T) => void) =>
    (v: T) => {
      set(v);
      setPage(1);
    };

  if (!can.recent) {
    return (
      <p className="text-sm text-panel-muted">
        Viewing call history needs the recent-calls permission.
      </p>
    );
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="grid grid-cols-2 gap-2">
        <Select
          label="Status"
          value={status}
          onChange={(e) => reset(setStatus)(e.target.value)}
          options={STATUS_OPTIONS.map(([value, label]) => ({ value, label }))}
        />
        {can.allCalls ? (
          <Select
            label="Owner"
            value={owner}
            onChange={(e) => reset(setOwner)(e.target.value)}
            options={[
              { value: "all", label: "Everyone" },
              { value: "me", label: "My calls" },
            ]}
          />
        ) : (
          <Input
            label="Search"
            value={q}
            onChange={(e) => reset(setQ)(e.target.value)}
            placeholder="Number or lead"
          />
        )}
        {can.allCalls ? (
          <div className="col-span-2">
            <Input
              label="Search"
              value={q}
              onChange={(e) => reset(setQ)(e.target.value)}
              placeholder="Number or lead (3+ characters)"
            />
          </div>
        ) : null}
        <Input
          label="From"
          type="date"
          value={from}
          onChange={(e) => reset(setFrom)(e.target.value)}
        />
        <Input label="To" type="date" value={to} onChange={(e) => reset(setTo)(e.target.value)} />
      </div>

      {calls.error ? (
        <ErrorState title="Couldn’t load calls" description={calls.error} onRetry={calls.reload} />
      ) : !calls.data ? (
        <Skeleton className="h-48" />
      ) : calls.data.items.length === 0 ? (
        <EmptyState
          compact
          title={status || q || from || to ? "No calls match" : "No manual calls yet"}
          description="Calls you place from the dialer appear here with their real status."
        />
      ) : (
        <ul className="flex flex-col divide-y divide-panel-border" aria-label="Recent calls">
          {calls.data.items.map((c) => (
            <li key={c.id} className="flex items-center gap-2 py-2">
              <button
                type="button"
                onClick={() => setOpen(c.id)}
                className="min-w-0 flex-1 rounded-[var(--radius-sm)] px-1 py-0.5 text-left hover:bg-panel-sunken"
                aria-label={`Call details: ${c.lead_name ?? c.destination}, ${CALL_STATUS_LABEL[c.status] ?? c.status}`}
              >
                <span className="flex items-center justify-between gap-2">
                  <span className="truncate text-sm font-medium text-panel-text">
                    {c.lead_name ?? c.destination}
                  </span>
                  <Badge tone={CALL_STATUS_TONE[c.status] ?? "neutral"}>
                    {CALL_STATUS_LABEL[c.status] ?? c.status}
                  </Badge>
                </span>
                <span className="mt-0.5 flex items-center gap-1.5 text-xs text-panel-muted">
                  <span>{relativeTime(c.created_at)}</span>
                  <span aria-hidden="true">·</span>
                  <span className="tabular-nums">{formatDuration(c.duration_seconds)}</span>
                  {can.allCalls && c.owner_name ? <span>· {c.owner_name}</span> : null}
                  {c.disposition ? (
                    <span>· {DISPOSITION_LABEL[c.disposition] ?? c.disposition}</span>
                  ) : null}
                  {c.note_count ? (
                    <span
                      className="inline-flex items-center gap-0.5"
                      title={`${c.note_count} note(s)`}
                    >
                      · <NotebookPen size={11} aria-label={`${c.note_count} notes`} />
                    </span>
                  ) : null}
                </span>
              </button>
              <IconButton
                label={`Redial ${c.lead_name ?? c.destination}`}
                icon={<PhoneForwarded size={16} />}
                disabledReason={
                  c.destination.includes("•") ? "Number hidden for your role." : undefined
                }
                onClick={() => onRedial(c)}
              />
            </li>
          ))}
        </ul>
      )}

      {calls.data && calls.data.total > PAGE_SIZE ? (
        <div className="flex items-center justify-between text-xs text-panel-muted">
          <span>
            Page {page} of {pages} · {calls.data.total} calls
          </span>
          <div className="flex gap-1">
            <IconButton
              label="Previous page"
              icon={<ChevronLeft size={16} />}
              disabledReason={page <= 1 ? "First page." : undefined}
              onClick={() => setPage((p) => p - 1)}
            />
            <IconButton
              label="Next page"
              icon={<ChevronRight size={16} />}
              disabledReason={page >= pages ? "Last page." : undefined}
              onClick={() => setPage((p) => p + 1)}
            />
          </div>
        </div>
      ) : null}

      {open ? (
        <CallDetailDialog
          callId={open}
          defaultZone={defaultZone}
          onClose={() => {
            setOpen(null);
            calls.reload();
          }}
        />
      ) : null}
    </div>
  );
}

function CallDetailDialog({
  callId,
  defaultZone,
  onClose,
}: {
  callId: string;
  defaultZone: string;
  onClose: () => void;
}) {
  const { tid, dialer } = useDialer();
  const detail = useResource(
    tid && `${tid}:dialer-call:${callId}`,
    useCallback((s: AbortSignal) => dialer!.call(callId, { signal: s }), [dialer, callId]),
  );
  const d = detail.data;
  return (
    <Dialog
      open
      onClose={onClose}
      title={d ? (d.lead?.name ?? d.call.destination) : "Call"}
      description={
        d
          ? `${CALL_STATUS_LABEL[d.call.status] ?? d.call.status} · ${CHANNEL_LABEL[d.call.channel] ?? d.call.channel} · ${new Date(d.call.created_at).toLocaleString()}`
          : undefined
      }
      className="w-[min(36rem,94vw)]"
      footer={
        <Button variant="secondary" onClick={onClose}>
          Close
        </Button>
      }
    >
      {detail.error ? (
        <ErrorState
          title="Couldn’t load this call"
          description={detail.error}
          onRetry={detail.reload}
        />
      ) : !d ? (
        <Skeleton className="h-64" />
      ) : (
        <div className="flex flex-col gap-4">
          <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
            <dt className="text-panel-muted">To</dt>
            <dd className="font-mono tabular-nums">{d.call.destination}</dd>
            <dt className="text-panel-muted">From</dt>
            <dd className="font-mono tabular-nums">
              {d.call.from_number ?? "—"}
              {d.caller_label ? ` (${d.caller_label})` : ""}
            </dd>
            <dt className="text-panel-muted">Duration</dt>
            <dd className="tabular-nums">{formatDuration(d.call.duration_seconds)}</dd>
            {d.call.owner_name ? (
              <>
                <dt className="text-panel-muted">Placed by</dt>
                <dd>{d.call.owner_name}</dd>
              </>
            ) : null}
            {d.call.error_message ? (
              <>
                <dt className="text-panel-muted">Result</dt>
                <dd>{d.call.error_message}</dd>
              </>
            ) : null}
          </dl>
          <CallWrapUp detail={d} defaultZone={defaultZone} onChanged={detail.reload} />
        </div>
      )}
    </Dialog>
  );
}
