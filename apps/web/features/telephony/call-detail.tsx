"use client";

import { AlertTriangle } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { Badge, Button, ErrorState, Panel, Skeleton, useToast } from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import { useResource } from "@/features/crm/use-resource";

import { CallStatusChip } from "./chips";
import { CALL_STATUS_LABEL, formatDuration } from "./labels";
import { useTelephony } from "./use-telephony";

/** In-flight calls refresh every few seconds (webhooks update the server; we never guess). */
export const CALL_POLL_MS = 4_000;

function fmt(iso: string | null): string {
  return iso ? new Date(iso).toLocaleString() : "—";
}

export function CallDetail({ callId }: { callId: string }) {
  const { tid, tel, can } = useTelephony();
  const { notify } = useToast();
  const detail = useResource(
    tid && `${tid}:tel-call:${callId}`,
    useCallback((s: AbortSignal) => tel!.call(callId, { signal: s }), [tel, callId]),
  );
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const terminal = detail.data?.call.terminal ?? false;
  const { reload } = detail;

  useEffect(() => {
    if (!detail.data || terminal) return;
    const id = setInterval(reload, CALL_POLL_MS);
    return () => clearInterval(id);
  }, [detail.data, terminal, reload]);

  if (detail.error && !detail.data)
    return (
      <Panel>
        <ErrorState title="Couldn’t load call" description={detail.error} onRetry={reload} />
      </Panel>
    );
  if (!detail.data || !tel) return <Skeleton className="h-96 rounded-[var(--radius-lg)]" />;
  const { call, events } = detail.data;

  async function act(kind: "hangup" | "reconcile") {
    if (!tel) return;
    setBusy(kind);
    setError(null);
    try {
      const updated = kind === "hangup" ? await tel.hangup(call.id) : await tel.reconcile(call.id);
      notify({
        title: kind === "hangup" ? "Hang-up sent" : "Checked with provider",
        description: `Status: ${CALL_STATUS_LABEL[updated.status] ?? updated.status}`,
        tone: "success",
      });
      reload();
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(null);
    }
  }

  const hangupReason = !can.hangup
    ? "Requires permission to hang up calls."
    : call.terminal
      ? "This call has ended."
      : !call.provider_call_id
        ? "The provider has not confirmed this call yet — check status first."
        : undefined;
  const reconcileReason = can.placeCalls ? undefined : "Requires the call permission.";

  return (
    <div className="flex flex-col gap-4">
      {error ? <FormAlert tone="error">{error}</FormAlert> : null}
      {call.status === "unknown" ? (
        <FormAlert tone="info">
          The provider’s response was lost, so we don’t know yet whether this call was placed. It
          was <strong>not</strong> retried automatically. Use “Check status with provider” to
          resolve it.
        </FormAlert>
      ) : null}
      <Panel
        title={<span className="font-mono tabular">{call.destination}</span>}
        actions={
          <span className="flex items-center gap-2">
            {!call.terminal ? (
              <span className="text-xs text-panel-muted" aria-live="polite">
                Live — refreshing every {CALL_POLL_MS / 1000}s
              </span>
            ) : null}
            <CallStatusChip status={call.status} />
          </span>
        }
      >
        <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-3">
          <Item label="From">
            <span className="font-mono">{call.from_number ?? "—"}</span>
          </Item>
          <Item label="Direction">{call.direction}</Item>
          <Item label="Source">{call.source_type}</Item>
          <Item label="Requested">{fmt(call.start_requested_at)}</Item>
          <Item label="Answered">{fmt(call.answered_at)}</Item>
          <Item label="Ended">{fmt(call.ended_at)}</Item>
          <Item label="Duration">{formatDuration(call.duration_seconds)}</Item>
          <Item label="Provider status">{call.provider_status ?? "—"}</Item>
          <Item label="Provider call ID">
            <span className="font-mono text-xs break-all">
              {call.provider_call_id ?? "Not confirmed"}
            </span>
          </Item>
        </dl>
        {call.error_message ? (
          <p className="mt-3 flex items-start gap-1.5 text-sm text-danger-ink">
            <AlertTriangle size={16} className="mt-0.5 shrink-0" aria-hidden="true" />
            {call.error_message}
            {call.error_code ? (
              <span className="font-mono text-xs">({call.error_code})</span>
            ) : null}
          </p>
        ) : null}
        <div className="mt-4 flex flex-wrap gap-2 border-t border-panel-border pt-4">
          <Button
            variant="danger"
            loading={busy === "hangup"}
            disabled={!!hangupReason || !!busy}
            disabledReason={hangupReason}
            onClick={() => void act("hangup")}
          >
            Hang up
          </Button>
          <Button
            variant="secondary"
            loading={busy === "reconcile"}
            disabled={!!reconcileReason || !!busy}
            disabledReason={reconcileReason}
            onClick={() => void act("reconcile")}
          >
            Check status with provider
          </Button>
        </div>
      </Panel>
      <Panel title="Timeline">
        {events.length === 0 ? (
          <p className="text-sm text-panel-muted">No events recorded yet.</p>
        ) : (
          <ol className="flex flex-col gap-3" aria-label="Call events">
            {events.map((e) => (
              <li key={e.id} className="flex items-start gap-3 text-sm">
                <span
                  className={
                    e.applied
                      ? "mt-1.5 size-2 shrink-0 rounded-full bg-secondary"
                      : "mt-1.5 size-2 shrink-0 rounded-full border border-panel-border"
                  }
                  aria-hidden="true"
                />
                <span className="min-w-0 flex-1">
                  <span className="flex flex-wrap items-center gap-2">
                    <span className="font-medium">
                      {e.status ? (CALL_STATUS_LABEL[e.status] ?? e.status) : e.event_type}
                    </span>
                    {!e.applied ? <Badge tone="neutral">Late — recorded, not applied</Badge> : null}
                  </span>
                  <span className="block text-xs text-panel-muted">
                    {e.event_type}
                    {e.provider_status ? ` · provider: ${e.provider_status}` : ""} ·{" "}
                    {fmt(e.event_timestamp ?? e.received_at)}
                  </span>
                </span>
              </li>
            ))}
          </ol>
        )}
      </Panel>
    </div>
  );
}

function Item({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="text-[13px] text-panel-muted">{label}</dt>
      <dd className="mt-0.5 min-w-0">{children}</dd>
    </div>
  );
}
