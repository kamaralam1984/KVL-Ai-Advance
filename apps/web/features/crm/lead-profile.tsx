"use client";

import {
  Archive,
  ArchiveRestore,
  Ban,
  History,
  Pencil,
  ShieldCheck,
  StickyNote,
  Tags,
  Trash2,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useCallback, useState } from "react";

import {
  Badge,
  Button,
  Dialog,
  EmptyState,
  ErrorState,
  Input,
  Panel,
  Select,
  Skeleton,
  useToast,
} from "@/components/ui";
import { useAuth } from "@/features/auth/auth-provider";
import { describeError } from "@/features/auth/schemas";
import { relativeTime } from "@/features/dashboard/format";
import {
  CALL_STATUS_LABEL,
  CHANNEL_LABEL,
  DISPOSITION_LABEL,
  formatDuration,
} from "@/features/dialer/labels";
import type { Lead } from "@/lib/api/contracts";
import { formatDateTime } from "@/lib/utilities/format";

import { EligibilityChip, StatusChip, TagChip } from "./chips";
import { ACTIVITY_LABEL, SOURCE_LABEL, STATUS_LABEL } from "./labels";
import { LeadForm } from "./lead-form";
import { useCrm } from "./use-crm";
import { useResource } from "./use-resource";

export function LeadProfile({ leadId }: { leadId: string }) {
  const { tid, crm } = useCrm();
  const fetchLead = useCallback(
    (s: AbortSignal) => crm!.lead(leadId, { signal: s }),
    [crm, leadId],
  );
  const lead = useResource(tid && `${tid}:lead:${leadId}`, fetchLead);
  const [editing, setEditing] = useState(false);
  const [historyTick, setHistoryTick] = useState(0);

  if (lead.error && !lead.data) {
    return (
      <Panel>
        <ErrorState title="Lead not available" description={lead.error} onRetry={lead.reload} />
      </Panel>
    );
  }
  if (!lead.data) return <Skeleton className="h-96 rounded-[var(--radius-lg)]" />;
  const l = lead.data;
  const updated = (next: Lead) => {
    lead.setData(next);
    setHistoryTick((t) => t + 1);
  };

  return (
    <div className="flex flex-col gap-4">
      <LeadHeader lead={l} onEdit={() => setEditing(true)} onChanged={updated} />
      {editing ? (
        <LeadForm
          lead={l}
          onCancel={() => setEditing(false)}
          onSaved={(next) => {
            updated(next);
            setEditing(false);
          }}
        />
      ) : (
        <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_24rem]">
          <div className="flex min-w-0 flex-col gap-4">
            <DetailsPanel lead={l} />
            <NotesPanel leadId={l.id} onChanged={() => setHistoryTick((t) => t + 1)} />
          </div>
          <div className="flex flex-col gap-4">
            <CompliancePanel lead={l} onChanged={updated} />
            <TagsPanel lead={l} onChanged={updated} />
            <ActivityPanel leadId={l.id} tick={historyTick} />
          </div>
        </div>
      )}
    </div>
  );
}

function LeadHeader({
  lead: l,
  onEdit,
  onChanged,
}: {
  lead: Lead;
  onEdit: () => void;
  onChanged: (l: Lead) => void;
}) {
  const { canTenant, handleAuthError } = useAuth();
  const { crm } = useCrm();
  const { notify } = useToast();
  const router = useRouter();
  const [confirm, setConfirm] = useState<"archive" | "delete" | null>(null);
  const [busy, setBusy] = useState(false);

  async function act() {
    if (!crm || !confirm) return;
    setBusy(true);
    try {
      if (confirm === "delete") {
        await crm.remove(l.id);
        notify({ tone: "success", title: "Lead permanently deleted" });
        router.replace("/crm/leads");
        return;
      }
      onChanged(await crm.archive(l.id));
      notify({ tone: "success", title: "Lead archived" });
      setConfirm(null);
    } catch (err) {
      if (!handleAuthError(err))
        notify({ tone: "error", title: "Action failed", description: describeError(err) });
    } finally {
      setBusy(false);
    }
  }

  async function restore() {
    if (!crm) return;
    try {
      onChanged(await crm.restore(l.id));
      notify({ tone: "success", title: "Lead restored" });
    } catch (err) {
      if (!handleAuthError(err))
        notify({ tone: "error", title: "Couldn’t restore", description: describeError(err) });
    }
  }

  return (
    <header className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
      <div className="min-w-0">
        <nav aria-label="Breadcrumb" className="text-xs text-shell-muted">
          <Link href="/crm/leads" className="hover:text-shell-text">
            Leads
          </Link>{" "}
          <span aria-hidden="true">›</span> {l.name}
        </nav>
        <h1 className="mt-1 truncate text-2xl font-semibold text-shell-text">{l.name}</h1>
        <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[13px] text-shell-muted">
          <StatusChip status={l.status} />
          <EligibilityChip value={l.contact_eligibility} />
          {l.archived_at ? (
            <Badge tone="warning" surface="shell">
              Archived {relativeTime(l.archived_at)}
            </Badge>
          ) : null}
          <span>
            Owner: <span className="text-shell-text">{l.assigned_user_name ?? "Unassigned"}</span>
          </span>
          {l.company_name ? <span>· {l.company_name}</span> : null}
        </div>
      </div>
      <div className="flex flex-wrap gap-2">
        {l.archived_at ? (
          <>
            {canTenant("crm.leads.archive") ? (
              <Button
                tone="shell"
                variant="secondary"
                size="sm"
                onClick={() => void restore()}
                leadingIcon={<ArchiveRestore size={14} aria-hidden="true" />}
              >
                Restore
              </Button>
            ) : null}
            {canTenant("crm.leads.delete") ? (
              <Button
                variant="danger"
                size="sm"
                onClick={() => setConfirm("delete")}
                leadingIcon={<Trash2 size={14} aria-hidden="true" />}
              >
                Delete permanently
              </Button>
            ) : null}
          </>
        ) : (
          <>
            <Button
              tone="shell"
              variant="secondary"
              size="sm"
              onClick={onEdit}
              disabledReason={l.can_edit ? undefined : "You can only edit leads assigned to you"}
              leadingIcon={<Pencil size={14} aria-hidden="true" />}
            >
              Edit
            </Button>
            {canTenant("crm.leads.archive") ? (
              <Button
                tone="shell"
                variant="secondary"
                size="sm"
                onClick={() => setConfirm("archive")}
                leadingIcon={<Archive size={14} aria-hidden="true" />}
              >
                Archive
              </Button>
            ) : null}
          </>
        )}
      </div>
      <Dialog
        open={confirm !== null}
        onClose={() => setConfirm(null)}
        title={confirm === "delete" ? "Delete this lead permanently?" : "Archive this lead?"}
        description={
          confirm === "delete"
            ? "This removes the lead, its notes, tags, custom values and history. It cannot be undone."
            : "Archived leads leave active lists and campaigns. You can restore them later."
        }
        footer={
          <>
            <Button variant="secondary" onClick={() => setConfirm(null)}>
              Cancel
            </Button>
            <Button variant="danger" loading={busy} onClick={() => void act()}>
              {confirm === "delete" ? "Delete permanently" : "Archive"}
            </Button>
          </>
        }
      />
    </header>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <>
      <dt className="text-panel-muted">{label}</dt>
      <dd className="min-w-0 break-words">
        {children ?? <span className="text-panel-muted">—</span>}
      </dd>
    </>
  );
}

function DetailsPanel({ lead: l }: { lead: Lead }) {
  const { fields } = useCrm();
  const addr = Object.values(l.address ?? {})
    .filter(Boolean)
    .join(", ");
  return (
    <Panel title="Details">
      <dl className="grid grid-cols-[9rem_minmax(0,1fr)] gap-x-3 gap-y-2.5 text-sm">
        <Row label="Phone">
          {l.phone ? <span className="font-mono tabular">{l.phone}</span> : null}
        </Row>
        <Row label="Email">{l.email}</Row>
        {l.contact_masked ? (
          <Row label="">
            <span className="text-xs text-panel-muted">
              Contact details are partly hidden for your role.
            </span>
          </Row>
        ) : null}
        <Row label="Company">{l.company_name}</Row>
        <Row label="Job title">{l.job_title}</Row>
        <Row label="Website">
          {l.website ? (
            <a
              href={l.website}
              target="_blank"
              rel="noopener noreferrer nofollow"
              className="text-primary-ink underline"
            >
              {l.website}
            </a>
          ) : null}
        </Row>
        <Row label="Address">{addr || null}</Row>
        <Row label="Language">{l.preferred_language}</Row>
        <Row label="Source">
          {SOURCE_LABEL[l.source] ?? l.source}
          {l.source_detail ? ` · ${l.source_detail}` : ""}
        </Row>
        <Row label="Priority">
          {l.priority ? l.priority[0]!.toUpperCase() + l.priority.slice(1) : null}
        </Row>
        <Row label="Next action">
          {l.next_action_at ? (
            <>
              {formatDateTime(l.next_action_at)}
              {l.next_action_note ? ` — ${l.next_action_note}` : ""}
            </>
          ) : null}
        </Row>
        {(fields.data ?? []).map((f) => {
          const v = l.custom_fields?.[f.field_key];
          return (
            <Row key={f.id} label={f.label}>
              {v === undefined || v === null
                ? null
                : Array.isArray(v)
                  ? v.join(", ")
                  : typeof v === "boolean"
                    ? v
                      ? "Yes"
                      : "No"
                    : String(v)}
            </Row>
          );
        })}
        <Row label="Created">{formatDateTime(l.created_at)}</Row>
      </dl>
    </Panel>
  );
}

function CompliancePanel({ lead: l, onChanged }: { lead: Lead; onChanged: (l: Lead) => void }) {
  const { canTenant, handleAuthError } = useAuth();
  const { crm } = useCrm();
  const { notify } = useToast();
  const [dialog, setDialog] = useState<"dnc_on" | "dnc_off" | "consent" | null>(null);
  const [reason, setReason] = useState("");
  const [consent, setConsent] = useState({ status: "granted", source: "", scope: "calls" });
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!crm || !dialog) return;
    setBusy(true);
    try {
      const next =
        dialog === "consent"
          ? await crm.setConsent(l.id, {
              status: consent.status,
              source: consent.source || undefined,
              scope: consent.scope || undefined,
            })
          : await crm.setDnc(l.id, dialog === "dnc_on", reason);
      onChanged(next);
      setDialog(null);
      setReason("");
      notify({
        tone: "success",
        title:
          dialog === "consent"
            ? "Consent recorded"
            : dialog === "dnc_on"
              ? "Marked do-not-contact"
              : "Do-not-contact cleared",
      });
    } catch (err) {
      if (!handleAuthError(err))
        notify({ tone: "error", title: "Couldn’t update", description: describeError(err) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <Panel title="Contact & consent" icon={<ShieldCheck size={16} />}>
      <dl className="grid grid-cols-[7.5rem_minmax(0,1fr)] gap-x-3 gap-y-2 text-sm">
        <Row label="Eligibility">
          <EligibilityChip value={l.contact_eligibility} />
        </Row>
        <Row label="Do not contact">
          {l.do_not_contact ? (
            <span className="text-danger-ink">
              Yes — {l.dnc_reason}
              {l.dnc_at ? ` (${relativeTime(l.dnc_at)})` : ""}
            </span>
          ) : (
            "No"
          )}
        </Row>
        <Row label="Consent">
          {l.consent_status === "unknown" ? (
            "Not recorded"
          ) : (
            <>
              {l.consent_status}
              {l.consent_source ? ` · ${l.consent_source}` : ""}
              {l.consent_scope ? ` · ${l.consent_scope}` : ""}
            </>
          )}
        </Row>
      </dl>
      <p className="mt-3 text-xs text-panel-muted">
        Future campaigns will only call eligible leads. Do-not-contact always overrides consent and
        pipeline status.
      </p>
      <div className="mt-3 flex flex-wrap gap-2">
        {!l.do_not_contact ? (
          <Button
            size="sm"
            variant="secondary"
            onClick={() => setDialog("dnc_on")}
            disabledReason={l.can_edit ? undefined : "You can only change leads assigned to you"}
            leadingIcon={<Ban size={14} aria-hidden="true" />}
          >
            Mark do-not-contact
          </Button>
        ) : canTenant("crm.dnc.manage") ? (
          <Button size="sm" variant="secondary" onClick={() => setDialog("dnc_off")}>
            Clear do-not-contact
          </Button>
        ) : null}
        {canTenant("crm.dnc.manage") ? (
          <Button size="sm" variant="secondary" onClick={() => setDialog("consent")}>
            Record consent
          </Button>
        ) : null}
      </div>
      <Dialog
        open={dialog !== null}
        onClose={() => setDialog(null)}
        title={
          dialog === "consent"
            ? "Record consent evidence"
            : dialog === "dnc_on"
              ? "Mark do-not-contact"
              : "Clear do-not-contact"
        }
        description={
          dialog === "dnc_off"
            ? "Only clear this when the person has clearly asked to be contacted again. The change is audited."
            : undefined
        }
      >
        <form onSubmit={submit} className="flex flex-col gap-3">
          {dialog === "consent" ? (
            <>
              <Select
                label="Consent status"
                value={consent.status}
                onChange={(e) => setConsent((c) => ({ ...c, status: e.target.value }))}
                options={[
                  { value: "granted", label: "Granted" },
                  { value: "denied", label: "Denied" },
                  { value: "withdrawn", label: "Withdrawn" },
                  { value: "unknown", label: "Unknown" },
                ]}
              />
              <Input
                label="Evidence / source"
                value={consent.source}
                onChange={(e) => setConsent((c) => ({ ...c, source: e.target.value }))}
                maxLength={200}
                hint="e.g. Signed web form #1234, recorded call"
              />
              <Input
                label="Scope"
                value={consent.scope}
                onChange={(e) => setConsent((c) => ({ ...c, scope: e.target.value }))}
                maxLength={100}
                hint="e.g. calls, SMS, marketing"
              />
            </>
          ) : (
            <Input
              label="Reason"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              minLength={3}
              maxLength={200}
              required
            />
          )}
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={() => setDialog(null)}>
              Cancel
            </Button>
            <Button
              type="submit"
              loading={busy}
              disabledReason={
                dialog !== "consent" && reason.trim().length < 3 ? "Give a reason" : undefined
              }
            >
              Save
            </Button>
          </div>
        </form>
      </Dialog>
    </Panel>
  );
}

function TagsPanel({ lead: l, onChanged }: { lead: Lead; onChanged: (l: Lead) => void }) {
  const { handleAuthError } = useAuth();
  const { crm, tags } = useCrm();
  const { notify } = useToast();
  const [editing, setEditing] = useState(false);
  const [ids, setIds] = useState<string[]>(l.tags.map((t) => t.id));

  async function save() {
    if (!crm) return;
    try {
      onChanged(await crm.setTags(l.id, ids));
      setEditing(false);
    } catch (err) {
      if (!handleAuthError(err))
        notify({ tone: "error", title: "Couldn’t update tags", description: describeError(err) });
    }
  }

  return (
    <Panel
      title="Tags"
      icon={<Tags size={16} />}
      actions={
        l.can_edit && !editing ? (
          <Button
            size="sm"
            variant="ghost"
            onClick={() => {
              setIds(l.tags.map((t) => t.id));
              setEditing(true);
            }}
          >
            Edit
          </Button>
        ) : null
      }
    >
      {editing ? (
        <div className="flex flex-col gap-2">
          {(tags.data ?? []).length === 0 ? (
            <p className="text-sm text-panel-muted">No tags yet. Create them in Tags & fields.</p>
          ) : null}
          <div className="flex flex-wrap gap-3">
            {(tags.data ?? []).map((t) => (
              <label key={t.id} className="inline-flex items-center gap-1.5 text-sm">
                <input
                  type="checkbox"
                  className="size-4 accent-primary"
                  checked={ids.includes(t.id)}
                  onChange={() =>
                    setIds((x) => (x.includes(t.id) ? x.filter((i) => i !== t.id) : [...x, t.id]))
                  }
                />
                <TagChip tag={t} />
              </label>
            ))}
          </div>
          <div className="flex gap-2">
            <Button size="sm" onClick={() => void save()}>
              Save tags
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
              Cancel
            </Button>
          </div>
        </div>
      ) : l.tags.length ? (
        <div className="flex flex-wrap gap-1.5">
          {l.tags.map((t) => (
            <TagChip key={t.id} tag={t} />
          ))}
        </div>
      ) : (
        <p className="text-sm text-panel-muted">No tags.</p>
      )}
    </Panel>
  );
}

function NotesPanel({ leadId, onChanged }: { leadId: string; onChanged: () => void }) {
  const { canTenant, handleAuthError } = useAuth();
  const { tid, crm } = useCrm();
  const { notify } = useToast();
  const fetchNotes = useCallback(
    (s: AbortSignal) => crm!.notes(leadId, { signal: s }),
    [crm, leadId],
  );
  const notes = useResource(tid && `${tid}:notes:${leadId}`, fetchNotes);
  const [body, setBody] = useState("");
  const [busy, setBusy] = useState(false);

  async function add(e: FormEvent) {
    e.preventDefault();
    if (!crm || !body.trim()) return;
    setBusy(true);
    try {
      await crm.addNote(leadId, body.trim());
      setBody("");
      notes.reload();
      onChanged();
    } catch (err) {
      if (!handleAuthError(err))
        notify({ tone: "error", title: "Couldn’t add note", description: describeError(err) });
    } finally {
      setBusy(false);
    }
  }

  async function remove(id: string) {
    if (!crm) return;
    try {
      await crm.deleteNote(leadId, id);
      notes.reload();
      onChanged();
    } catch (err) {
      if (!handleAuthError(err))
        notify({ tone: "error", title: "Couldn’t delete note", description: describeError(err) });
    }
  }

  return (
    <Panel title="Notes" icon={<StickyNote size={16} />}>
      {canTenant("crm.notes.write") ? (
        <form onSubmit={add} className="mb-4 flex flex-col gap-2">
          <label htmlFor="new-note" className="sr-only">
            New note
          </label>
          <textarea
            id="new-note"
            value={body}
            onChange={(e) => setBody(e.target.value)}
            maxLength={5000}
            rows={3}
            placeholder="Add a note…"
            className="w-full rounded-[var(--radius-sm)] border border-panel-border bg-panel-surface p-2.5 text-sm"
          />
          <div>
            <Button
              type="submit"
              size="sm"
              loading={busy}
              disabledReason={body.trim() ? undefined : "Write a note first"}
            >
              Add note
            </Button>
          </div>
        </form>
      ) : null}
      {notes.error ? (
        <ErrorState title="Couldn’t load notes" description={notes.error} onRetry={notes.reload} />
      ) : !notes.data ? (
        <Skeleton className="h-16" />
      ) : notes.data.length === 0 ? (
        <EmptyState compact title="No notes yet" />
      ) : (
        <ul className="flex flex-col divide-y divide-panel-border">
          {notes.data.map((n) => (
            <li key={n.id} className="py-2.5">
              <p className="text-sm break-words whitespace-pre-wrap">{n.body}</p>
              <p className="mt-1 flex items-center gap-2 text-xs text-panel-muted">
                {n.author_name ?? "Former member"} · {relativeTime(n.created_at)}
                {n.can_delete ? (
                  <button
                    type="button"
                    className="underline hover:text-danger-ink"
                    onClick={() => void remove(n.id)}
                  >
                    Delete
                  </button>
                ) : null}
              </p>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

function describeActivity(type: string, d: Record<string, unknown>): string | null {
  if (type === "lead.status_changed")
    return `${STATUS_LABEL[String(d.from)] ?? d.from} → ${STATUS_LABEL[String(d.to)] ?? d.to}`;
  if (type === "lead.updated" && Array.isArray(d.fields))
    return `Changed: ${(d.fields as string[]).join(", ").replaceAll("_", " ")}`;
  if (type === "lead.tags_changed" && Array.isArray(d.added) && d.added.length)
    return `Added ${(d.added as string[]).join(", ")}`;
  if (typeof d.reason === "string") return d.reason;
  if (type === "lead.consent_updated") return `${String(d.from)} → ${String(d.to)}`;
  if (type === "call.placed" && typeof d.channel === "string")
    return CHANNEL_LABEL[d.channel] ?? null;
  if (type === "call.ended" && typeof d.status === "string") {
    const status = CALL_STATUS_LABEL[d.status] ?? d.status;
    return typeof d.duration_seconds === "number"
      ? `${status} · ${formatDuration(d.duration_seconds)}`
      : status;
  }
  if (type === "call.outcome_set" && typeof d.outcome === "string")
    return DISPOSITION_LABEL[d.outcome] ?? d.outcome;
  if (type === "call.follow_up_set" && typeof d.follow_up_at === "string")
    return `For ${formatDateTime(d.follow_up_at)}`;
  return null;
}

function ActivityPanel({ leadId, tick }: { leadId: string; tick: number }) {
  const { tid, crm } = useCrm();
  const fetchActivity = useCallback(
    (s: AbortSignal) => crm!.activity(leadId, undefined, { signal: s }),
    [crm, leadId],
  );
  const activity = useResource(tid && `${tid}:activity:${leadId}:${tick}`, fetchActivity);
  return (
    <Panel title="History" icon={<History size={16} />}>
      {activity.error ? (
        <ErrorState
          title="Couldn’t load history"
          description={activity.error}
          onRetry={activity.reload}
        />
      ) : !activity.data ? (
        <Skeleton className="h-24" />
      ) : (
        <ol
          className="relative flex flex-col gap-3 border-l border-panel-border pl-4"
          aria-label="Lead history"
        >
          {activity.data.items.map((e) => {
            const detail = describeActivity(e.event_type, e.details);
            return (
              <li key={e.id} className="relative">
                <span
                  aria-hidden="true"
                  className="absolute top-1.5 -left-[21px] size-2.5 rounded-full border-2 border-panel-surface bg-secondary"
                />
                <p className="text-[13px] font-medium">
                  {ACTIVITY_LABEL[e.event_type] ?? e.event_type}
                </p>
                <p className="text-xs text-panel-muted">
                  {detail ? `${detail} · ` : ""}
                  {e.actor_name ?? "System"} ·{" "}
                  <time dateTime={e.created_at}>{relativeTime(e.created_at)}</time>
                  {typeof e.details.call_id === "string" ? (
                    <>
                      {" · "}
                      <Link
                        href={`/telephony/calls/${e.details.call_id}`}
                        className="underline hover:text-panel-text"
                      >
                        View call
                      </Link>
                    </>
                  ) : null}
                </p>
              </li>
            );
          })}
        </ol>
      )}
    </Panel>
  );
}
