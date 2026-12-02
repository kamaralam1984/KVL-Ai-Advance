"use client";

import { Building2, CalendarClock, PhoneForwarded, Search, UserRound, X } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { Badge, Button, EmptyState, ErrorState, IconButton, Skeleton } from "@/components/ui";
import { describeError } from "@/features/auth/schemas";
import { useResource } from "@/features/crm/use-resource";
import { relativeTime } from "@/features/dashboard/format";
import type { DialerContact } from "@/lib/api/contracts";

import { activityLabel, CALL_STATUS_LABEL, DISPOSITION_LABEL, eligibility } from "./labels";
import { useDialer } from "./use-dialer";

/** CRM lookup. Choosing a lead only shows its context; the number goes into the dialer
 * only when the user presses "Use this number" (spec §7: explicit interaction). */
export function ContactSearch({
  selectedId,
  onSelect,
}: {
  selectedId: string | null;
  onSelect: (id: string | null) => void;
}) {
  const { dialer, can } = useDialer();
  const [q, setQ] = useState("");
  const term = q.trim();
  // Results are stored with the term they answer, so stale ones are never shown.
  const [found, setFound] = useState<{ term: string; items: DialerContact[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const results = term.length >= 2 && found?.term === term ? found.items : null;

  useEffect(() => {
    if (!dialer || term.length < 2) return;
    const c = new AbortController();
    const id = setTimeout(() => {
      dialer
        .contacts(term, { signal: c.signal })
        .then((items) => {
          setFound({ term, items });
          setError(null);
        })
        .catch((e) => !c.signal.aborted && setError(describeError(e)));
    }, 250);
    return () => {
      clearTimeout(id);
      c.abort();
    };
  }, [dialer, term]);

  if (!can.search) {
    return (
      <p className="text-sm text-panel-muted">Contact search needs CRM and dialer-search access.</p>
    );
  }
  return (
    <div className="flex flex-col gap-3">
      <div className="relative">
        <Search
          size={15}
          aria-hidden="true"
          className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-panel-muted"
        />
        <label htmlFor="dialer-contact-search" className="sr-only">
          Search leads by name, phone or company
        </label>
        <input
          id="dialer-contact-search"
          type="search"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Search name, phone, company…"
          autoComplete="off"
          className="h-10 w-full rounded-[var(--radius-sm)] border border-panel-border bg-panel-surface pr-3 pl-9 text-sm text-panel-text placeholder:text-panel-muted/80 focus-visible:border-primary"
        />
      </div>
      {error ? <p className="text-xs text-danger-ink">{error}</p> : null}
      {term.length < 2 ? (
        <p className="text-xs text-panel-muted">Type at least 2 characters.</p>
      ) : results === null ? (
        <p className="text-xs text-panel-muted">Searching…</p>
      ) : results.length === 0 ? (
        <p className="text-sm text-panel-muted">No leads with a phone number match.</p>
      ) : (
        <ul className="flex flex-col gap-1" aria-label="Matching leads">
          {results.map((r) => {
            const e = eligibility(r.eligibility);
            const active = r.id === selectedId;
            return (
              <li key={r.id}>
                <button
                  type="button"
                  aria-pressed={active}
                  onClick={() => onSelect(active ? null : r.id)}
                  className={`flex w-full items-start justify-between gap-2 rounded-[var(--radius-sm)] border px-3 py-2 text-left ${
                    active
                      ? "border-primary/60 bg-primary/5"
                      : "border-transparent hover:border-panel-border hover:bg-panel-sunken"
                  }`}
                >
                  <span className="min-w-0">
                    <span className="block truncate text-sm font-medium text-panel-text">
                      {r.name}
                    </span>
                    <span className="block truncate font-mono text-xs text-panel-muted tabular-nums">
                      {r.phone ?? "—"}
                      {r.company ? ` · ${r.company}` : ""}
                    </span>
                  </span>
                  <Badge tone={e.tone} className="shrink-0">
                    {e.label}
                  </Badge>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

export function ContactContext({
  leadId,
  onUseNumber,
  onClose,
  canDial,
}: {
  leadId: string;
  onUseNumber: (leadId: string, phone: string, name: string) => void;
  onClose: () => void;
  canDial: boolean;
}) {
  const { tid, dialer } = useDialer();
  const ctx = useResource(
    tid && `${tid}:dialer-contact:${leadId}`,
    useCallback((s: AbortSignal) => dialer!.contact(leadId, { signal: s }), [dialer, leadId]),
  );
  if (ctx.error) {
    return (
      <ErrorState title="Couldn’t load this lead" description={ctx.error} onRetry={ctx.reload} />
    );
  }
  if (!ctx.data) return <Skeleton className="h-56" />;
  const lead = ctx.data;
  const e = eligibility(lead.eligibility);
  const useReason = !canDial
    ? "Placing calls needs the dialer permission."
    : !lead.phone || lead.phone_masked
      ? "This lead's number is hidden for your role."
      : lead.eligibility !== "eligible"
        ? "Record consent on the lead before calling (and no do-not-contact)."
        : undefined;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="flex items-center gap-2 text-base font-semibold text-panel-text">
            <UserRound size={16} aria-hidden="true" className="text-primary-ink" />
            <span className="truncate">{lead.name}</span>
          </p>
          {lead.company ? (
            <p className="mt-0.5 flex items-center gap-1.5 text-xs text-panel-muted">
              <Building2 size={12} aria-hidden="true" /> {lead.company}
            </p>
          ) : null}
        </div>
        <IconButton label="Close lead" icon={<X size={16} />} onClick={onClose} />
      </div>

      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1.5 text-sm">
        <dt className="text-panel-muted">Phone</dt>
        <dd className="font-mono tabular-nums">{lead.phone ?? "—"}</dd>
        <dt className="text-panel-muted">Status</dt>
        <dd className="capitalize">{lead.status.replace(/_/g, " ")}</dd>
        <dt className="text-panel-muted">Owner</dt>
        <dd>{lead.assigned_to ?? "Unassigned"}</dd>
        <dt className="text-panel-muted">Calling</dt>
        <dd>
          <Badge tone={e.tone}>{e.label}</Badge>
        </dd>
      </dl>

      {lead.tags.length ? (
        <ul className="flex flex-wrap gap-1.5" aria-label="Tags">
          {lead.tags.map((t) => (
            <li key={t.name}>
              <Badge>{t.name}</Badge>
            </li>
          ))}
        </ul>
      ) : null}

      {lead.next_action_at ? (
        <p className="flex items-start gap-2 rounded-[var(--radius-sm)] bg-panel-sunken px-3 py-2 text-xs text-panel-text">
          <CalendarClock
            size={14}
            aria-hidden="true"
            className="mt-0.5 shrink-0 text-primary-ink"
          />
          Next action {relativeTime(lead.next_action_at)}
          {lead.next_action_note ? ` — ${lead.next_action_note}` : ""}
        </p>
      ) : null}

      <Button
        leadingIcon={<PhoneForwarded size={16} />}
        disabledReason={useReason}
        onClick={() => lead.phone && onUseNumber(lead.id, lead.phone, lead.name)}
      >
        Use this number
      </Button>

      <div>
        <h3 className="mb-1.5 text-xs font-semibold tracking-wide text-panel-muted uppercase">
          Call history
        </h3>
        {lead.recent_calls.length ? (
          <ul className="flex flex-col gap-1 text-xs">
            {lead.recent_calls.map((c) => (
              <li key={c.id} className="flex justify-between gap-2">
                <span>
                  {CALL_STATUS_LABEL[c.status] ?? c.status}
                  {c.disposition ? ` · ${DISPOSITION_LABEL[c.disposition] ?? c.disposition}` : ""}
                </span>
                <span className="text-panel-muted">{relativeTime(c.created_at)}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-xs text-panel-muted">No calls you can see yet.</p>
        )}
      </div>
      <div>
        <h3 className="mb-1.5 text-xs font-semibold tracking-wide text-panel-muted uppercase">
          Recent activity
        </h3>
        {lead.recent_activity.length ? (
          <ul className="flex flex-col gap-1 text-xs">
            {lead.recent_activity.map((a, i) => (
              <li key={`${a.event_type}-${i}`} className="flex justify-between gap-2">
                <span>{activityLabel(a.event_type)}</span>
                <span className="text-panel-muted">{relativeTime(a.created_at)}</span>
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState compact title="No activity yet" />
        )}
      </div>
      <Link
        href={`/crm/leads/${lead.id}`}
        className="text-sm font-medium text-primary-ink underline-offset-2 hover:underline"
      >
        Open lead in CRM
      </Link>
    </div>
  );
}
