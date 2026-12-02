"use client";

import { Pencil, Plus, Save, Trash2, UserPlus } from "lucide-react";
import { useMemo, useState } from "react";

import { Device, Lamp } from "@/components/device/device";
import { Knob } from "@/components/device/knob";
import {
  Badge,
  Button,
  Checkbox,
  Dialog,
  ErrorState,
  Input,
  Panel,
  Select,
  Skeleton,
  Toggle,
} from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import { api } from "@/lib/api/client";
import type { CcQueue, CcSettings } from "@/lib/api/contracts";

import { CcTable } from "./table";
import { fmtSeconds, useCallCenterApi, useCcResource } from "./use-call-center";

const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"] as const;
const STRATEGY_LABEL: Record<string, string> = {
  round_robin: "Round robin (take turns)",
  longest_idle: "Longest idle agent first",
  skills: "Best skill match",
  priority: "Priority across queues",
  direct: "One named agent",
};

export function CallCenterSetup() {
  const { can } = useCallCenterApi();
  return (
    <div className="flex flex-col gap-4">
      <SettingsDevice />
      <Teams />
      <Queues />
      <Dispositions />
      {!can.settings && !can.teamManage && !can.queueManage ? (
        <p className="text-sm text-panel-muted">You can view the setup; changes need a manager.</p>
      ) : null}
    </div>
  );
}

function SettingsDevice() {
  const { tid, cc, can } = useCallCenterApi();
  const res = useCcResource(tid ? `cc-settings:${tid}` : null, (signal) =>
    cc!.settings({ signal }),
  );
  const [draft, setDraft] = useState<CcSettings | null>(null);
  const [msg, setMsg] = useState<{ tone: "error" | "success"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  if (res.error) return <ErrorState title="Couldn't load settings" description={res.error} />;
  if (!res.data || !cc) return <Skeleton className="h-48" />;
  const s = draft ?? res.data;
  const dirty = draft != null;
  const set = (patch: Partial<CcSettings>) => setDraft({ ...s, ...patch });
  const ro = can.settings ? undefined : "You need call-center settings permission.";
  return (
    <Device
      title="Call handling"
      subtitle="Applies to every agent in this workspace"
      status={
        <Lamp
          on={s.recording_policy === "all"}
          label={s.recording_policy === "all" ? "Recording on" : "Recording off"}
          tone={s.recording_policy === "all" ? "bad" : "warn"}
        />
      }
    >
      <div className="flex flex-wrap items-end gap-6">
        <Knob
          label="Wrap-up time"
          value={s.wrap_up_s}
          min={0}
          max={300}
          step={5}
          onChange={(v) => set({ wrap_up_s: v })}
          format={(v) => fmtSeconds(v)}
          disabled={Boolean(ro)}
          hint="After a call the agent is not offered new calls for this long."
        />
        <Knob
          label="Offer timeout"
          value={s.offer_timeout_s}
          min={10}
          max={120}
          step={5}
          onChange={(v) => set({ offer_timeout_s: v })}
          format={(v) => `${v}s`}
          disabled={Boolean(ro)}
          hint="How long an agent has to accept before the call goes to the next agent."
        />
        <div className="flex flex-col gap-3">
          <Toggle
            label="Back to Available after wrap-up"
            checked={s.auto_available_after_wrap_up}
            onCheckedChange={(v) => set({ auto_available_after_wrap_up: v })}
            disabledReason={ro}
            tone="shell"
          />
        </div>
      </div>
      <div className="mt-4 grid gap-4 border-t border-[var(--dev-border)] pt-4 md:grid-cols-[1fr_auto]">
        <div className="flex flex-col gap-3">
          <Toggle
            label="Record every queue call"
            checked={s.recording_policy === "all"}
            onCheckedChange={(v) => set({ recording_policy: v ? "all" : "off" })}
            disabledReason={ro}
            tone="shell"
          />
          <Toggle
            label="Allow supervisors to listen, whisper and barge"
            checked={Boolean(s.monitoring_enabled)}
            onCheckedChange={(v) => set({ monitoring_enabled: v })}
            disabledReason={ro}
            tone="shell"
          />
          <label className="flex flex-col gap-1 text-sm">
            <span>Disclosure callers hear first (required for recording or monitoring)</span>
            <input
              className="rounded-[var(--radius-sm)] border border-[var(--dev-border)] bg-black/20 p-2 text-sm"
              value={s.recording_disclosure ?? ""}
              onChange={(e) => set({ recording_disclosure: e.target.value })}
              maxLength={300}
              disabled={Boolean(ro)}
              placeholder="This call may be recorded and monitored for quality and training."
            />
          </label>
          <p className="max-w-md text-[11px] text-[var(--dev-muted)]">
            Recordings stay with your telephony provider and play through short links that expire in
            5 minutes. Every play and download is audited; download is a separate permission. Check
            local law before recording or monitoring calls.
          </p>
        </div>
        <Knob
          label="Keep recordings"
          value={s.recording_retention_days ?? 30}
          min={1}
          max={365}
          step={1}
          onChange={(v) => set({ recording_retention_days: v })}
          format={(v) => `${v} days`}
          disabled={Boolean(ro)}
          hint="Recordings are deleted at the provider after this many days."
        />
      </div>
      {msg ? (
        <div className="mt-3">
          <FormAlert tone={msg.tone}>{msg.text}</FormAlert>
        </div>
      ) : null}
      <div className="mt-3 flex gap-2">
        <Button
          tone="shell"
          leadingIcon={<Save size={14} />}
          loading={busy}
          disabledReason={ro ?? (dirty ? undefined : "No changes.")}
          onClick={() => {
            setBusy(true);
            setMsg(null);
            cc.saveSettings({
              version: res.data!.version,
              wrap_up_s: s.wrap_up_s,
              offer_timeout_s: s.offer_timeout_s,
              auto_available_after_wrap_up: s.auto_available_after_wrap_up,
              recording_policy: s.recording_policy,
              monitoring_enabled: s.monitoring_enabled,
              recording_retention_days: s.recording_retention_days,
              recording_disclosure: s.recording_disclosure ?? "",
            })
              .then((saved) => {
                res.setData(saved);
                setDraft(null);
                setMsg({ tone: "success", text: "Settings saved." });
              })
              .catch((e: unknown) => setMsg({ tone: "error", text: describeError(e) }))
              .finally(() => setBusy(false));
          }}
        >
          Save settings
        </Button>
        {dirty ? (
          <Button tone="shell" variant="ghost" onClick={() => setDraft(null)}>
            Discard
          </Button>
        ) : null}
      </div>
    </Device>
  );
}

function Teams() {
  const { tid, cc, can } = useCallCenterApi();
  const teams = useCcResource(tid ? `cc-teams:${tid}` : null, (signal) => cc!.teams({ signal }));
  const members = useCcResource(tid && can.teamManage ? `members:${tid}` : null, (signal) =>
    api.members(tid!, { signal }),
  );
  const [name, setName] = useState("");
  const [add, setAdd] = useState<{ teamId: string; userId: string; skills: string; role: string }>({
    teamId: "",
    userId: "",
    skills: "",
    role: "agent",
  });
  const [msg, setMsg] = useState<{ tone: "error" | "success"; text: string } | null>(null);
  if (teams.error) return <ErrorState title="Couldn't load teams" description={teams.error} />;
  if (!teams.data || !cc) return <Skeleton className="h-40" />;
  const ro = can.teamManage ? undefined : "You need team management permission.";
  const act = (fn: () => Promise<unknown>, ok: string) =>
    fn()
      .then(() => {
        setMsg({ tone: "success", text: ok });
        teams.reload();
      })
      .catch((e: unknown) => setMsg({ tone: "error", text: describeError(e) }));
  const people = (members.data?.members ?? []).filter((m) => m.status === "active");
  return (
    <Panel title="Teams">
      <div className="flex flex-col gap-4">
        {msg ? <FormAlert tone={msg.tone}>{msg.text}</FormAlert> : null}
        {teams.data.items.length === 0 ? (
          <p className="text-sm text-panel-muted">
            No teams yet. Create one, then add agents to it.
          </p>
        ) : null}
        {teams.data.items.map((t) => (
          <div key={t.id} className="rounded-[var(--radius-md)] border border-panel-border p-3">
            <p className="font-semibold">{t.name}</p>
            <ul className="mt-2 flex flex-col gap-1 text-sm">
              {t.members.map((m) => (
                <li key={m.id} className="flex flex-wrap items-center gap-2">
                  <span>{m.name}</span>
                  <Badge tone="neutral">{m.role.replace("_", " ")}</Badge>
                  {m.skills.map((s) => (
                    <Badge key={s} tone="info">
                      {s}
                    </Badge>
                  ))}
                  <Button
                    size="sm"
                    variant="ghost"
                    aria-label={`Remove ${m.name} from ${t.name}`}
                    leadingIcon={<Trash2 size={14} />}
                    disabledReason={ro}
                    onClick={() => act(() => cc.removeMember(t.id, m.id), `${m.name} removed.`)}
                  />
                </li>
              ))}
              {t.members.length === 0 ? <li className="text-panel-muted">No members.</li> : null}
            </ul>
          </div>
        ))}
        {can.teamManage ? (
          <div className="grid gap-3 md:grid-cols-2">
            <form
              className="flex items-end gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                if (name.trim())
                  void act(() => cc.createTeam({ name: name.trim() }), "Team created.").then(() =>
                    setName(""),
                  );
              }}
            >
              <div className="flex-1">
                <Input
                  label="New team"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  maxLength={80}
                />
              </div>
              <Button
                type="submit"
                leadingIcon={<Plus size={14} />}
                disabledReason={name.trim() ? undefined : "Enter a name."}
              >
                Create team
              </Button>
            </form>
            <form
              className="grid grid-cols-2 items-end gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                void act(
                  () =>
                    cc.saveMember(add.teamId, {
                      user_id: add.userId,
                      role: add.role,
                      skills: add.skills
                        .split(",")
                        .map((s) => s.trim())
                        .filter(Boolean),
                    }),
                  "Member saved.",
                );
              }}
            >
              <Select
                label="Team"
                value={add.teamId}
                onChange={(e) => setAdd({ ...add, teamId: e.target.value })}
                options={[
                  { value: "", label: "Choose…" },
                  ...teams.data.items.map((t) => ({ value: t.id, label: t.name })),
                ]}
              />
              <Select
                label="Person"
                value={add.userId}
                onChange={(e) => setAdd({ ...add, userId: e.target.value })}
                options={[
                  { value: "", label: "Choose…" },
                  ...people.map((m) => ({ value: m.user_id, label: m.full_name })),
                ]}
              />
              <Select
                label="Team role"
                value={add.role}
                onChange={(e) => setAdd({ ...add, role: e.target.value })}
                options={["agent", "senior_agent", "team_lead", "supervisor"].map((r) => ({
                  value: r,
                  label: r.replace("_", " "),
                }))}
              />
              <Input
                label="Skills (comma separated)"
                value={add.skills}
                onChange={(e) => setAdd({ ...add, skills: e.target.value })}
                placeholder="hindi, sales"
              />
              <Button
                type="submit"
                leadingIcon={<UserPlus size={14} />}
                disabledReason={
                  add.teamId && add.userId ? undefined : "Choose a team and a person."
                }
              >
                Add to team
              </Button>
            </form>
          </div>
        ) : null}
      </div>
    </Panel>
  );
}

function Queues() {
  const { tid, cc, can } = useCallCenterApi();
  const queues = useCcResource(tid ? `cc-queues:${tid}` : null, (signal) => cc!.queues({ signal }));
  const [edit, setEdit] = useState<CcQueue | "new" | null>(null);
  const [msg, setMsg] = useState<{ tone: "error" | "success"; text: string } | null>(null);
  if (queues.error) return <ErrorState title="Couldn't load queues" description={queues.error} />;
  if (!queues.data || !cc) return <Skeleton className="h-40" />;
  return (
    <div className="flex flex-col gap-2">
      {msg ? <FormAlert tone={msg.tone}>{msg.text}</FormAlert> : null}
      <CcTable
        caption="Queues"
        columns={[
          { key: "name", header: "Queue" },
          { key: "routing", header: "Routing" },
          { key: "limits", header: "Limits" },
          { key: "state", header: "State" },
          { key: "act", header: "", width: "w-28" },
        ]}
        rows={queues.data.items.map((q) => ({
          id: q.id,
          cells: {
            name: q.name,
            routing: `${STRATEGY_LABEL[q.strategy] ?? q.strategy}${q.skills.length ? ` · needs ${q.skills.join(", ")}` : ""}`,
            limits: `max ${q.max_size} waiting · ${fmtSeconds(q.max_wait_s)} max wait · ${q.number_ids.length} number(s)`,
            state: q.paused
              ? "Paused"
              : !q.enabled
                ? "Disabled"
                : q.open_now
                  ? "Open"
                  : "Closed (hours)",
            act: (
              <Button
                size="sm"
                variant="secondary"
                leadingIcon={<Pencil size={14} />}
                disabledReason={
                  can.queueManage ? undefined : "You need queue management permission."
                }
                onClick={() => setEdit(q)}
              >
                Edit
              </Button>
            ),
          },
        }))}
        empty="No queues yet. A queue connects your phone numbers to a team."
      />
      {can.queueManage ? (
        <div>
          <Button leadingIcon={<Plus size={14} />} onClick={() => setEdit("new")}>
            New queue
          </Button>
        </div>
      ) : null}
      {edit ? (
        <QueueDialog
          queue={edit === "new" ? null : edit}
          queues={queues.data.items}
          onClose={() => setEdit(null)}
          onSaved={(problems) => {
            setEdit(null);
            queues.reload();
            setMsg(
              problems.length
                ? { tone: "error", text: `Queue saved, but: ${problems.join(" ")}` }
                : { tone: "success", text: "Queue saved. Its numbers now ring this queue." },
            );
          }}
        />
      ) : null}
    </div>
  );
}

function QueueDialog({
  queue,
  queues,
  onClose,
  onSaved,
}: {
  queue: CcQueue | null;
  queues: CcQueue[];
  onClose: () => void;
  onSaved: (problems: string[]) => void;
}) {
  const { tid, cc, can } = useCallCenterApi();
  const teams = useCcResource(tid ? `cc-teams:${tid}` : null, (signal) => cc!.teams({ signal }));
  const numbers = useCcResource(tid ? `numbers:${tid}` : null, (signal) =>
    api.telephony(tid!).numbers({ signal }),
  );
  const hours = queue && "timezone" in queue.business_hours ? queue.business_hours : null;
  const [f, setF] = useState({
    name: queue?.name ?? "",
    team_id: queue?.team_id ?? "",
    strategy: queue?.strategy ?? "longest_idle",
    skills: queue?.skills.join(", ") ?? "",
    direct_user_id: queue?.direct_user_id ?? "",
    priority: queue?.priority ?? 5,
    max_wait_s: queue?.max_wait_s ?? 300,
    max_size: queue?.max_size ?? 20,
    overflow_queue_id: queue?.overflow_queue_id ?? "",
    greeting:
      queue?.greeting ?? "Thank you for calling. Please hold, an agent will be with you shortly.",
    closed_message:
      queue?.closed_message ?? "We are closed right now. Please call again during business hours.",
    script: queue?.script ?? "",
    number_ids: queue?.number_ids ?? [],
    enabled: queue?.enabled ?? true,
    recording: queue?.recording ?? "inherit",
    useHours: Boolean(hours),
    tz: hours?.timezone ?? Intl.DateTimeFormat().resolvedOptions().timeZone,
    days: hours?.days ?? ["mon", "tue", "wed", "thu", "fri"],
    start: hours?.start ?? "09:00",
    end: hours?.end ?? "18:00",
  });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const agents = useMemo(() => {
    const m = new Map<string, string>();
    for (const t of teams.data?.items ?? []) for (const a of t.members) m.set(a.user_id, a.name);
    return [...m].map(([value, label]) => ({ value, label }));
  }, [teams.data]);
  const voiceNumbers = (numbers.data ?? []).filter((n) => n.enabled && n.status === "active");
  return (
    <Dialog
      open
      onClose={onClose}
      title={queue ? `Edit ${queue.name}` : "New queue"}
      className="w-[min(46rem,calc(100vw-2rem))]"
      footer={
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button
            loading={busy}
            leadingIcon={<Save size={14} />}
            disabledReason={f.name.trim() && f.team_id ? undefined : "Name and team are required."}
            onClick={() => {
              if (!cc) return;
              setBusy(true);
              setErr(null);
              cc.saveQueue(queue?.id ?? null, {
                name: f.name.trim(),
                team_id: f.team_id,
                strategy: f.strategy,
                skills: f.skills
                  .split(",")
                  .map((s) => s.trim())
                  .filter(Boolean),
                direct_user_id: f.strategy === "direct" ? f.direct_user_id || null : null,
                priority: f.priority,
                max_wait_s: f.max_wait_s,
                max_size: f.max_size,
                overflow_queue_id: f.overflow_queue_id || null,
                business_hours: f.useHours
                  ? { timezone: f.tz, days: f.days, start: f.start, end: f.end }
                  : null,
                greeting: f.greeting,
                closed_message: f.closed_message,
                script: f.script,
                number_ids: f.number_ids,
                enabled: f.enabled,
                recording: f.recording,
              })
                .then((r) => onSaved(r.number_problems))
                .catch((e: unknown) => setErr(describeError(e)))
                .finally(() => setBusy(false));
            }}
          >
            Save queue
          </Button>
        </div>
      }
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <Input
          label="Name"
          value={f.name}
          onChange={(e) => setF({ ...f, name: e.target.value })}
          maxLength={80}
        />
        <Select
          label="Team"
          value={f.team_id}
          onChange={(e) => setF({ ...f, team_id: e.target.value })}
          options={[
            { value: "", label: "Choose…" },
            ...(teams.data?.items ?? []).map((t) => ({ value: t.id, label: t.name })),
          ]}
        />
        <Select
          label="Routing"
          value={f.strategy}
          onChange={(e) => setF({ ...f, strategy: e.target.value })}
          options={Object.entries(STRATEGY_LABEL).map(([value, label]) => ({ value, label }))}
          disabled={!can.routing}
          hint={can.routing ? undefined : "Changing routing needs routing permission."}
        />
        {f.strategy === "direct" ? (
          <Select
            label="Agent to ring"
            value={f.direct_user_id}
            onChange={(e) => setF({ ...f, direct_user_id: e.target.value })}
            options={[{ value: "", label: "Choose…" }, ...agents]}
          />
        ) : (
          <Input
            label="Required skills (comma separated)"
            value={f.skills}
            onChange={(e) => setF({ ...f, skills: e.target.value })}
            disabled={!can.routing}
          />
        )}
        <Input
          label="Priority (1 = first)"
          type="number"
          min={1}
          max={10}
          value={f.priority}
          onChange={(e) => setF({ ...f, priority: Number(e.target.value) })}
        />
        <Input
          label="Max wait (seconds)"
          type="number"
          min={30}
          max={3600}
          value={f.max_wait_s}
          onChange={(e) => setF({ ...f, max_wait_s: Number(e.target.value) })}
        />
        <Input
          label="Max callers waiting"
          type="number"
          min={1}
          max={500}
          value={f.max_size}
          onChange={(e) => setF({ ...f, max_size: Number(e.target.value) })}
        />
        <Select
          label="When full or max wait passes"
          value={f.overflow_queue_id}
          onChange={(e) => setF({ ...f, overflow_queue_id: e.target.value })}
          options={[
            { value: "", label: "Play the closed message and end" },
            ...queues
              .filter((q) => q.id !== queue?.id)
              .map((q) => ({ value: q.id, label: `Move to ${q.name}` })),
          ]}
        />
        <Input
          label="Greeting (spoken)"
          value={f.greeting}
          onChange={(e) => setF({ ...f, greeting: e.target.value })}
          maxLength={600}
        />
        <Input
          label="Closed / unavailable message"
          value={f.closed_message}
          onChange={(e) => setF({ ...f, closed_message: e.target.value })}
          maxLength={600}
        />
        <label className="flex flex-col gap-1 text-sm sm:col-span-2">
          <span>Agent script</span>
          <textarea
            className="min-h-20 rounded-[var(--radius-sm)] border border-panel-border bg-transparent p-2 text-sm"
            value={f.script}
            onChange={(e) => setF({ ...f, script: e.target.value })}
            maxLength={4000}
          />
        </label>
        <fieldset className="sm:col-span-2">
          <legend className="mb-1 text-sm font-medium">Numbers that ring this queue</legend>
          {voiceNumbers.length === 0 ? (
            <p className="text-sm text-panel-muted">
              No active numbers. Sync numbers under Telephony.
            </p>
          ) : (
            <div className="flex flex-wrap gap-3">
              {voiceNumbers.map((n) => (
                <Checkbox
                  key={n.id}
                  label={n.number ?? n.display_label ?? n.id.slice(0, 8)}
                  checked={f.number_ids.includes(n.id)}
                  onChange={(e) =>
                    setF({
                      ...f,
                      number_ids: e.target.checked
                        ? [...f.number_ids, n.id]
                        : f.number_ids.filter((x) => x !== n.id),
                    })
                  }
                />
              ))}
            </div>
          )}
        </fieldset>
        <fieldset className="sm:col-span-2">
          <legend className="mb-1 text-sm font-medium">Business hours</legend>
          <Toggle
            label="Only open during set hours"
            checked={f.useHours}
            onCheckedChange={(v) => setF({ ...f, useHours: v })}
          />
          {f.useHours ? (
            <div className="mt-2 grid gap-2 sm:grid-cols-3">
              <Input
                label="Time zone"
                value={f.tz}
                onChange={(e) => setF({ ...f, tz: e.target.value })}
              />
              <Input
                label="Opens"
                type="time"
                value={f.start}
                onChange={(e) => setF({ ...f, start: e.target.value })}
              />
              <Input
                label="Closes"
                type="time"
                value={f.end}
                onChange={(e) => setF({ ...f, end: e.target.value })}
              />
              <div className="flex flex-wrap gap-3 sm:col-span-3">
                {DAYS.map((d) => (
                  <Checkbox
                    key={d}
                    label={d.toUpperCase()}
                    checked={f.days.includes(d)}
                    onChange={(e) =>
                      setF({
                        ...f,
                        days: e.target.checked ? [...f.days, d] : f.days.filter((x) => x !== d),
                      })
                    }
                  />
                ))}
              </div>
            </div>
          ) : null}
        </fieldset>
        <Select
          label="Recording for this queue"
          value={f.recording}
          onChange={(e) => setF({ ...f, recording: e.target.value })}
          options={[
            { value: "inherit", label: "Workspace setting" },
            { value: "all", label: "Always record" },
            { value: "off", label: "Never record" },
          ]}
        />
        <Toggle
          label="Queue enabled"
          checked={f.enabled}
          onCheckedChange={(v) => setF({ ...f, enabled: v })}
        />
        {err ? (
          <div className="sm:col-span-2">
            <FormAlert tone="error">{err}</FormAlert>
          </div>
        ) : null}
      </div>
    </Dialog>
  );
}

function Dispositions() {
  const { tid, cc } = useCallCenterApi();
  const res = useCcResource(tid ? `cc-codes:${tid}` : null, (signal) =>
    cc!.dispositions({ signal }),
  );
  if (res.error) return <ErrorState title="Couldn't load outcomes" description={res.error} />;
  if (!res.data) return <Skeleton className="h-32" />;
  return (
    <CcTable
      caption="Call outcomes (dispositions)"
      columns={[
        { key: "label", header: "Outcome" },
        { key: "category", header: "Category" },
        { key: "rules", header: "Rules" },
      ]}
      rows={res.data.items.map((c) => ({
        id: c.id,
        cells: {
          label: c.enabled ? c.label : `${c.label} (off)`,
          category: c.category.replace("_", " "),
          rules:
            [
              c.requires_note && "note required",
              c.requires_follow_up && "follow-up required",
              c.category === "opt_out" && "sets do-not-contact",
            ]
              .filter(Boolean)
              .join(" · ") || "—",
        },
      }))}
      empty="No outcomes."
    />
  );
}
