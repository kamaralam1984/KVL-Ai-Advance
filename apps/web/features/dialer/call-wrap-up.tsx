"use client";

import { CalendarClock, Check, ClipboardCheck, NotebookPen, Pencil, X } from "lucide-react";
import { type FormEvent, useEffect, useMemo, useState } from "react";

import { Badge, Button, IconButton, Input, Select } from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import { relativeTime } from "@/features/dashboard/format";
import type { DialerCallDetail } from "@/lib/api/contracts";

import { DISPOSITION_LABEL } from "./labels";
import {
  browserTimeZone,
  COMMON_ZONES,
  formatInZone,
  utcToZonedLocal,
  zonedToUtcIso,
} from "./time";
import { useDialer } from "./use-dialer";

const textarea =
  "w-full rounded-[var(--radius-sm)] border border-panel-border bg-panel-surface px-3 py-2 text-sm text-panel-text placeholder:text-panel-muted/80 focus-visible:border-primary";

/** Notes, outcome and callback for one call. Every change is saved through the API and
 * the parent refreshes the call; nothing is kept only in the browser. */
export function CallWrapUp({
  detail,
  defaultZone,
  onChanged,
}: {
  detail: DialerCallDetail;
  defaultZone: string;
  onChanged: () => void;
}) {
  return (
    <div className="flex flex-col gap-5">
      <Disposition detail={detail} onChanged={onChanged} />
      <Notes detail={detail} onChanged={onChanged} />
      <FollowUps detail={detail} defaultZone={defaultZone} onChanged={onChanged} />
    </div>
  );
}

function Section({
  icon,
  title,
  children,
}: {
  icon: React.ReactNode;
  title: string;
  children: React.ReactNode;
}) {
  return (
    <section className="flex flex-col gap-2.5">
      <h3 className="flex items-center gap-2 text-[13px] font-semibold text-panel-text">
        <span aria-hidden="true" className="text-primary-ink">
          {icon}
        </span>
        {title}
      </h3>
      {children}
    </section>
  );
}

function Disposition({ detail, onChanged }: { detail: DialerCallDetail; onChanged: () => void }) {
  const { dialer, can } = useDialer();
  const current = detail.disposition;
  const [code, setCode] = useState(current?.code ?? "");
  const [note, setNote] = useState(current?.note ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const notStarted = detail.call.status === "created" && detail.call.channel !== "provider_message";
  const reason = !can.disposition
    ? "Saving outcomes needs the disposition permission."
    : notStarted
      ? "Save the outcome once the call has started."
      : !code
        ? "Choose an outcome first."
        : undefined;

  async function save(e: FormEvent) {
    e.preventDefault();
    if (!dialer || reason) return;
    setBusy(true);
    setError(null);
    try {
      await dialer.setDisposition(detail.call.id, code, note.trim() || null);
      setSaved(true);
      onChanged();
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Section icon={<ClipboardCheck size={15} />} title="Outcome">
      <form onSubmit={save} className="flex flex-col gap-2">
        <Select
          label="Call outcome"
          value={code}
          onChange={(e) => {
            setCode(e.target.value);
            setSaved(false);
          }}
          disabled={!can.disposition}
          options={[
            { value: "", label: "Choose an outcome…" },
            ...detail.disposition_codes.map((c) => ({
              value: c,
              label: DISPOSITION_LABEL[c] ?? c,
            })),
          ]}
        />
        <Input
          label="Outcome note (optional)"
          value={note}
          maxLength={500}
          onChange={(e) => {
            setNote(e.target.value);
            setSaved(false);
          }}
          disabled={!can.disposition}
        />
        {error ? <FormAlert tone="error">{error}</FormAlert> : null}
        <div className="flex items-center gap-3">
          <Button type="submit" size="sm" loading={busy} disabledReason={reason}>
            Save outcome
          </Button>
          {current ? (
            <span className="text-xs text-panel-muted" aria-live="polite">
              {saved ? "Saved. " : ""}Last saved by {current.user_name ?? "a teammate"}{" "}
              {relativeTime(current.updated_at)}
            </span>
          ) : null}
        </div>
      </form>
    </Section>
  );
}

function Notes({ detail, onChanged }: { detail: DialerCallDetail; onChanged: () => void }) {
  const { dialer, can } = useDialer();
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<{ id: string; body: string } | null>(null);

  async function add(e: FormEvent) {
    e.preventDefault();
    if (!dialer || !draft.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await dialer.addNote(detail.call.id, draft.trim());
      setDraft("");
      onChanged();
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(false);
    }
  }

  async function saveEdit() {
    if (!dialer || !editing) return;
    setBusy(true);
    setError(null);
    try {
      await dialer.editNote(detail.call.id, editing.id, editing.body.trim());
      setEditing(null);
      onChanged();
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Section icon={<NotebookPen size={15} />} title={`Notes (${detail.notes.length})`}>
      {detail.notes.length ? (
        <ul className="flex flex-col gap-2">
          {detail.notes.map((n) => (
            <li
              key={n.id}
              className="rounded-[var(--radius-sm)] border border-panel-border bg-panel-sunken px-3 py-2"
            >
              {editing?.id === n.id ? (
                <div className="flex flex-col gap-2">
                  <label className="sr-only" htmlFor={`edit-${n.id}`}>
                    Edit note
                  </label>
                  <textarea
                    id={`edit-${n.id}`}
                    className={textarea}
                    rows={3}
                    maxLength={2000}
                    value={editing.body}
                    onChange={(e) => setEditing({ id: n.id, body: e.target.value })}
                  />
                  <div className="flex gap-2">
                    <Button
                      size="sm"
                      loading={busy}
                      onClick={saveEdit}
                      disabledReason={!editing.body.trim() ? "Write something first." : undefined}
                    >
                      Save
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => setEditing(null)}>
                      Cancel
                    </Button>
                  </div>
                </div>
              ) : (
                <>
                  <p className="text-sm whitespace-pre-wrap break-words text-panel-text">
                    {n.body}
                  </p>
                  <div className="mt-1 flex items-center justify-between gap-2 text-xs text-panel-muted">
                    <span>
                      {n.author_name ?? "Former member"} · {relativeTime(n.created_at)}
                      {n.edited_at ? " · edited" : ""}
                    </span>
                    {n.can_edit ? (
                      <IconButton
                        label="Edit note"
                        icon={<Pencil size={14} />}
                        onClick={() => setEditing({ id: n.id, body: n.body })}
                      />
                    ) : null}
                  </div>
                </>
              )}
            </li>
          ))}
        </ul>
      ) : null}
      {can.addNotes ? (
        <form onSubmit={add} className="flex flex-col gap-2">
          <label
            htmlFor={`note-${detail.call.id}`}
            className="text-[13px] font-medium text-panel-text"
          >
            Add a note
          </label>
          <textarea
            id={`note-${detail.call.id}`}
            className={textarea}
            rows={2}
            maxLength={2000}
            placeholder="What was discussed? Plain text."
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
          />
          <div className="flex items-center justify-between">
            <span className="text-xs text-panel-muted tabular-nums">{draft.length}/2000</span>
            <Button
              type="submit"
              size="sm"
              variant="secondary"
              loading={busy && !editing}
              disabledReason={!draft.trim() ? "Write something first." : undefined}
            >
              Add note
            </Button>
          </div>
        </form>
      ) : (
        <p className="text-xs text-panel-muted">Adding notes needs the call-notes permission.</p>
      )}
      {error ? <FormAlert tone="error">{error}</FormAlert> : null}
    </Section>
  );
}

function FollowUps({
  detail,
  defaultZone,
  onChanged,
}: {
  detail: DialerCallDetail;
  defaultZone: string;
  onChanged: () => void;
}) {
  const { dialer, can } = useDialer();
  const zones = useMemo(() => {
    const set = new Set([defaultZone, browserTimeZone(), ...COMMON_ZONES]);
    return [...set];
  }, [defaultZone]);
  const [zone, setZone] = useState(defaultZone);
  const [when, setWhen] = useState(() =>
    utcToZonedLocal(Date.now() + 24 * 3600 * 1000, defaultZone),
  );
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 30_000);
    return () => clearInterval(id);
  }, []);
  const iso = zonedToUtcIso(when, zone);
  const reason = !can.followUp
    ? "Scheduling callbacks needs the follow-up permission."
    : !iso
      ? "Pick a date and time."
      : Date.parse(iso) <= now + 60_000
        ? "Choose a time in the future."
        : undefined;

  async function add(e: FormEvent) {
    e.preventDefault();
    if (!dialer || reason || !iso) return;
    setBusy(true);
    setError(null);
    try {
      await dialer.addFollowUp(detail.call.id, {
        follow_up_at: iso,
        timezone: zone,
        ...(note.trim() ? { note: note.trim() } : {}),
      });
      setNote("");
      onChanged();
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(false);
    }
  }

  async function mark(id: string, status: "done" | "cancelled") {
    if (!dialer) return;
    setError(null);
    try {
      await dialer.updateFollowUp(detail.call.id, id, { status });
      onChanged();
    } catch (err) {
      setError(describeError(err));
    }
  }

  return (
    <Section icon={<CalendarClock size={15} />} title="Callback">
      {detail.follow_ups.length ? (
        <ul className="flex flex-col gap-2">
          {detail.follow_ups.map((f) => (
            <li
              key={f.id}
              className="flex items-start justify-between gap-2 rounded-[var(--radius-sm)] border border-panel-border px-3 py-2"
            >
              <div className="min-w-0 text-sm">
                <p className="font-medium text-panel-text">
                  {formatInZone(f.follow_up_at, f.timezone)}{" "}
                  <span className="text-xs font-normal text-panel-muted">({f.timezone})</span>
                </p>
                {f.note ? <p className="text-xs text-panel-muted">{f.note}</p> : null}
              </div>
              {f.status === "pending" && can.followUp ? (
                <div className="flex shrink-0 gap-1">
                  <IconButton
                    label="Mark callback done"
                    icon={<Check size={15} />}
                    onClick={() => mark(f.id, "done")}
                  />
                  <IconButton
                    label="Cancel callback"
                    icon={<X size={15} />}
                    onClick={() => mark(f.id, "cancelled")}
                  />
                </div>
              ) : (
                <Badge tone={f.status === "done" ? "success" : "neutral"}>{f.status}</Badge>
              )}
            </li>
          ))}
        </ul>
      ) : null}
      {can.followUp ? (
        <form onSubmit={add} className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          <Input
            label="Call back at"
            type="datetime-local"
            value={when}
            onChange={(e) => setWhen(e.target.value)}
          />
          <Select
            label="Time zone"
            value={zone}
            onChange={(e) => setZone(e.target.value)}
            options={zones.map((z) => ({ value: z, label: z }))}
          />
          <div className="sm:col-span-2">
            <Input
              label="Callback note (optional)"
              value={note}
              maxLength={500}
              onChange={(e) => setNote(e.target.value)}
            />
          </div>
          <div className="flex items-center gap-3 sm:col-span-2">
            <Button
              type="submit"
              size="sm"
              variant="secondary"
              loading={busy}
              disabledReason={reason}
            >
              Schedule callback
            </Button>
            <span className="text-xs text-panel-muted">
              Reminder only — no call is placed automatically.
            </span>
          </div>
        </form>
      ) : null}
      {error ? <FormAlert tone="error">{error}</FormAlert> : null}
    </Section>
  );
}
