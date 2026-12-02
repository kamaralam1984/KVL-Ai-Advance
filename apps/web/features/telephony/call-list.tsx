"use client";

import { PhoneOutgoing } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useCallback, useMemo, useState } from "react";

import {
  Button,
  Dialog,
  EmptyState,
  ErrorState,
  Input,
  Panel,
  Select,
  Skeleton,
  TableShell,
} from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import { useResource } from "@/features/crm/use-resource";
import { ApiError } from "@/lib/api/client";
import { relativeTime } from "@/features/dashboard/format";

import { CallStatusChip } from "./chips";
import {
  CALL_STATUS_FILTERS,
  CALL_STATUS_LABEL,
  formatDuration,
  newIdempotencyKey,
} from "./labels";
import { useTelephony } from "./use-telephony";
import { useVisiblePoll } from "./use-visible-poll";

const PAGE_SIZE = 25;

export function CallList() {
  const { tid, tel, can } = useTelephony();
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [dialOpen, setDialOpen] = useState(false);
  const query = useMemo(() => {
    const q = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) });
    if (status) q.set("status", status);
    return q;
  }, [status, page]);
  const calls = useResource(
    tid && `${tid}:tel-calls:${query.toString()}`,
    useCallback((s: AbortSignal) => tel!.calls(query, { signal: s }), [tel, query]),
  );
  const anyActive = calls.data?.items.some((c) => !c.terminal) ?? false;
  useVisiblePoll(calls.reload, anyActive ? 5_000 : 30_000);
  const pages = calls.data ? Math.max(1, Math.ceil(calls.data.total / PAGE_SIZE)) : 1;
  const dialReason = can.placeCalls ? undefined : "Placing calls requires the call permission.";

  return (
    <Panel
      title="Calls"
      icon={<PhoneOutgoing size={16} />}
      actions={
        <div className="flex items-end gap-2">
          <Select
            label="Status"
            hideLabel
            value={status}
            onChange={(e) => {
              setStatus(e.target.value);
              setPage(1);
            }}
            options={[
              { value: "", label: "All statuses" },
              ...CALL_STATUS_FILTERS.map((s) => ({
                value: s,
                label: s === "active" ? "In flight" : (CALL_STATUS_LABEL[s] ?? s),
              })),
            ]}
          />
          <Button
            size="sm"
            disabled={!!dialReason}
            disabledReason={dialReason}
            onClick={() => setDialOpen(true)}
          >
            Place test call
          </Button>
        </div>
      }
    >
      {calls.error ? (
        <ErrorState title="Couldn’t load calls" description={calls.error} onRetry={calls.reload} />
      ) : !calls.data ? (
        <Skeleton className="h-64" />
      ) : (
        <>
          <TableShell
            caption="Calls"
            columns={[
              { key: "to", header: "To", width: "w-[10rem]" },
              {
                key: "from",
                header: "From",
                width: "w-[10rem]",
                className: "hidden lg:table-cell",
              },
              { key: "status", header: "Status", width: "w-[10rem]" },
              { key: "source", header: "Source", className: "hidden md:table-cell" },
              { key: "duration", header: "Duration", width: "w-[5.5rem]", align: "right" },
              { key: "when", header: "Created", width: "w-[7rem]", align: "right" },
            ]}
            isEmpty={calls.data.items.length === 0}
            empty={
              <EmptyState
                compact
                title={status ? "No calls match this filter" : "No calls yet"}
                description="Only calls actually sent to a provider appear here."
              />
            }
          >
            {calls.data.items.map((c) => (
              <tr key={c.id} className="border-b border-panel-border last:border-0">
                <td className="px-2 py-2 font-mono text-[13px] tabular">
                  <Link href={`/telephony/calls/${c.id}`} className="hover:text-primary-ink">
                    {c.destination}
                  </Link>
                </td>
                <td className="hidden px-2 py-2 font-mono text-[13px] tabular lg:table-cell">
                  {c.from_number ?? "—"}
                </td>
                <td className="px-2 py-2">
                  <CallStatusChip status={c.status} />
                </td>
                <td className="hidden px-2 py-2 capitalize md:table-cell">{c.source_type}</td>
                <td className="px-2 py-2 text-right tabular">
                  {formatDuration(c.duration_seconds)}
                </td>
                <td className="px-2 py-2 text-right text-xs text-panel-muted">
                  {relativeTime(c.created_at)}
                </td>
              </tr>
            ))}
          </TableShell>
          {pages > 1 ? (
            <div className="mt-3 flex items-center justify-end gap-2 text-sm">
              <Button
                size="sm"
                variant="secondary"
                disabled={page <= 1}
                disabledReason={page <= 1 ? "Already on the first page." : undefined}
                onClick={() => setPage((p) => p - 1)}
              >
                Previous
              </Button>
              <span className="tabular text-panel-muted">
                Page {page} of {pages}
              </span>
              <Button
                size="sm"
                variant="secondary"
                disabled={page >= pages}
                disabledReason={page >= pages ? "Already on the last page." : undefined}
                onClick={() => setPage((p) => p + 1)}
              >
                Next
              </Button>
            </div>
          ) : null}
        </>
      )}
      <TestCallDialog open={dialOpen} onClose={() => setDialOpen(false)} />
    </Panel>
  );
}

function TestCallDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const router = useRouter();
  const { tid, tel } = useTelephony();
  const providers = useResource(
    open && tid ? `${tid}:tel-providers` : null,
    useCallback((s: AbortSignal) => tel!.providers({ signal: s }), [tel]),
  );
  const numbers = useResource(
    open && tid ? `${tid}:tel-numbers` : null,
    useCallback((s: AbortSignal) => tel!.numbers({ signal: s }), [tel]),
  );
  const [providerId, setProviderId] = useState("");
  const [fromId, setFromId] = useState("");
  const [to, setTo] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // One key per intent: a retry after a timeout reuses it, so the server never places a duplicate.
  const [idemKey, setIdemKey] = useState(newIdempotencyKey);

  const active = (providers.data ?? []).filter((p) => p.enabled);
  const chosen = providerId || active[0]?.id || "";
  const usable = (numbers.data ?? []).filter(
    (n) =>
      n.provider_id === chosen && n.enabled && n.status === "active" && n.capabilities.outbound,
  );
  const from = fromId && usable.some((n) => n.id === fromId) ? fromId : (usable[0]?.id ?? "");
  const loading = !providers.data || !numbers.data;
  const blocker = loading
    ? undefined
    : active.length === 0
      ? "No active provider. Test and activate a provider first."
      : usable.length === 0
        ? "No enabled voice number on this provider. Sync numbers and enable one."
        : undefined;

  function close() {
    setError(null);
    setTo("");
    setIdemKey(newIdempotencyKey());
    onClose();
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!tel || blocker) return;
    setBusy(true);
    setError(null);
    try {
      const call = await tel.placeCall({
        provider_id: chosen,
        from_number_id: from,
        to: to.trim(),
        idempotency_key: idemKey,
      });
      setIdemKey(newIdempotencyKey());
      router.push(`/telephony/calls/${call.id}`);
    } catch (err) {
      // Key kept: retrying the same intent is safe (the server returns the original call).
      const lost = err instanceof ApiError && (err.kind === "timeout" || err.kind === "network");
      setError(
        lost
          ? "We couldn’t confirm whether the call was placed. Retrying is safe — it will not place a duplicate call."
          : describeError(err),
      );
      setBusy(false);
    }
  }

  return (
    <Dialog
      open={open}
      onClose={close}
      title="Place a test call"
      description="Calls a real phone number through your provider and plays a short verification message. Consent and do-not-contact rules are checked first."
    >
      {providers.error || numbers.error ? (
        <FormAlert tone="error">{providers.error ?? numbers.error}</FormAlert>
      ) : loading ? (
        <Skeleton className="h-40" />
      ) : (
        <form onSubmit={submit} className="flex flex-col gap-3" noValidate>
          {blocker ? <FormAlert tone="info">{blocker}</FormAlert> : null}
          {error ? <FormAlert tone="error">{error}</FormAlert> : null}
          <Select
            label="Provider"
            value={chosen}
            disabled={active.length === 0}
            onChange={(e) => setProviderId(e.target.value)}
            options={active.map((p) => ({ value: p.id, label: p.display_name }))}
          />
          <Select
            label="Call from"
            value={from}
            disabled={usable.length === 0}
            onChange={(e) => setFromId(e.target.value)}
            options={usable.map((n) => ({
              value: n.id,
              label: `${n.number ?? "Number"}${n.display_label ? ` — ${n.display_label}` : ""}`,
            }))}
          />
          <Input
            label="Phone number to call"
            type="tel"
            inputMode="tel"
            autoComplete="off"
            required
            value={to}
            placeholder="+91 98765 43210"
            hint="International format with country code (E.164)."
            onChange={(e) => setTo(e.target.value)}
          />
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={close}>
              Cancel
            </Button>
            <Button
              type="submit"
              loading={busy}
              disabled={!!blocker || !to.trim()}
              disabledReason={blocker ?? (!to.trim() ? "Enter a phone number." : undefined)}
            >
              Call now
            </Button>
          </div>
        </form>
      )}
    </Dialog>
  );
}
