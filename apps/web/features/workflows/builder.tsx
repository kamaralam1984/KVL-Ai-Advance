"use client";

import { ArrowDown, ArrowUp, Play, Plus, Send, Trash2, Webhook } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";

import {
  Badge,
  Button,
  Checkbox,
  ErrorState,
  Input,
  Panel,
  Select,
  Skeleton,
} from "@/components/ui";
import { RockerSwitch } from "@/components/device/switches";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import type { WfCatalog, WfDefinition, WfDetail, WfNode } from "@/lib/api/contracts";

import { useStableResource, useWorkflows } from "./use-workflows";

const NODE_LABEL: Record<string, string> = {
  condition: "Condition (if / else)",
  branch: "Branch (first match)",
  action: "Action",
  delay: "Delay",
  approval: "Approval",
  wait_event: "Wait for event",
  end: "End",
};
const EXITS: Record<string, string[]> = {
  condition: ["true", "false", "missing"],
  action: ["default"],
  delay: ["default"],
  approval: ["approved", "rejected"],
  wait_event: ["received", "timeout"],
  branch: ["default"],
  end: [],
};

type Leaf = { field: string; op: string; value?: unknown };

function asLeaf(c: Record<string, unknown> | null | undefined): Leaf {
  const l = (c ?? {}) as Partial<Leaf>;
  return { field: String(l.field ?? ""), op: String(l.op ?? "equals"), value: l.value };
}

export function WorkflowBuilder({ id }: { id: string }) {
  const { tid, wf, can } = useWorkflows();
  const res = useStableResource<WfDetail>(tid ? `wf:${tid}:${id}` : null, (signal) =>
    wf!.get(id, { signal }),
  );
  const cat = useStableResource<WfCatalog>(tid ? `wf-cat:${tid}` : null, (signal) =>
    wf!.catalog({ signal }),
  );
  const [draft, setDraft] = useState<WfDefinition | null>(null);
  const [rev, setRev] = useState(0);
  const [saved, setSaved] = useState<"saved" | "saving" | "dirty" | "conflict">("saved");
  const [msg, setMsg] = useState<{ tone: "error" | "success" | "info"; text: string } | null>(null);
  const [confirmSensitive, setConfirmSensitive] = useState(false);
  const dirty = useRef(false);

  useEffect(() => {
    if (res.data && !dirty.current) {
      const t = setTimeout(() => {
        setDraft(res.data!.draft as unknown as WfDefinition);
        setRev(res.data!.draft_revision);
      }, 0);
      return () => clearTimeout(t);
    }
  }, [res.data]);

  // Debounced autosave with optimistic concurrency.
  useEffect(() => {
    if (!draft || !dirty.current || !wf || !can.edit) return;
    const t = setTimeout(() => {
      setSaved("saving");
      wf.saveDraft(id, { draft, revision: rev })
        .then((d) => {
          dirty.current = false;
          setRev(d.draft_revision);
          res.setData(d);
          setSaved("saved");
        })
        .catch((e: unknown) => {
          setSaved(describeError(e).includes("Someone else") ? "conflict" : "dirty");
          setMsg({ tone: "error", text: describeError(e) });
        });
    }, 1200);
    return () => clearTimeout(t);
  }, [draft, rev, id, wf, can.edit, res]);

  const update = (d: WfDefinition) => {
    dirty.current = true;
    setSaved("dirty");
    setDraft(d);
  };
  if (res.error) return <ErrorState title="Couldn't load this workflow" description={res.error} />;
  if (!res.data || !draft || !cat.data || !wf) return <Skeleton className="h-96" />;
  const d = res.data;
  const keys = draft.nodes.map((n) => n.key);
  const setNode = (i: number, n: WfNode) =>
    update({ ...draft, nodes: draft.nodes.map((x, k) => (k === i ? n : x)) });
  const readOnly = !can.edit || d.status === "archived";
  const act = (p: Promise<unknown>, ok: string) =>
    p
      .then(() => {
        setMsg({ tone: "success", text: ok });
        dirty.current = false;
        res.reload();
      })
      .catch((e: unknown) => setMsg({ tone: "error", text: describeError(e) }));

  return (
    <div className="flex flex-col gap-4 kvl-plate rounded-[var(--radius-lg)] border border-panel-border bg-panel-surface p-3 text-panel-text sm:p-4">
      <div className="flex flex-wrap items-center gap-2">
        <Badge
          tone={
            d.status === "published" ? "success" : d.status === "paused" ? "warning" : "neutral"
          }
        >
          {d.status}
        </Badge>
        {d.published_version ? (
          <span className="text-sm">Live: v{d.published_version.number}</span>
        ) : (
          <span className="text-sm">Never published</span>
        )}
        <span className="text-xs text-panel-muted" role="status">
          Draft{" "}
          {saved === "saving"
            ? "saving…"
            : saved === "dirty"
              ? "has unsaved changes"
              : saved === "conflict"
                ? "conflict — reload"
                : "saved"}{" "}
          (rev {rev})
        </span>
        <span className="flex-1" />
        {d.published_version ? (
          <RockerSwitch
            label="Workflow live"
            checked={d.status === "published"}
            disabledReason={can.pause ? undefined : "You need permission to pause workflows."}
            onCheckedChange={(on: boolean) =>
              act(wf.state(id, on ? "resume" : "pause"), on ? "Resumed." : "Paused.")
            }
          />
        ) : null}
        {can.publish ? (
          <Button
            size="sm"
            variant="secondary"
            onClick={() => act(wf.state(id, "archive"), "Archived.")}
          >
            Archive
          </Button>
        ) : null}
      </div>
      {msg ? <FormAlert tone={msg.tone}>{msg.text}</FormAlert> : null}
      <div className="grid gap-4 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <div className="flex flex-col gap-4">
          <TriggerEditor draft={draft} cat={cat.data} disabled={readOnly} onChange={update} />
          <Panel title="Steps">
            <p className="mb-2 text-xs text-panel-muted">
              Each step names where to go next. The graph must always reach an End step (no loops).
            </p>
            <ol className="flex flex-col gap-3" aria-label="Workflow steps">
              {draft.nodes.map((n, i) => (
                <li key={i} className="rounded border border-panel-border p-3">
                  <div className="grid gap-2 sm:grid-cols-4 sm:items-end">
                    <Input
                      label="Step key"
                      value={n.key}
                      disabled={readOnly}
                      maxLength={40}
                      onChange={(e) =>
                        setNode(i, { ...n, key: e.target.value.replace(/[^a-zA-Z0-9_-]/g, "") })
                      }
                    />
                    <Select
                      label="Type"
                      value={n.type}
                      disabled={readOnly}
                      onChange={(e) =>
                        setNode(i, { key: n.key, type: e.target.value, label: n.label, next: {} })
                      }
                      options={Object.entries(NODE_LABEL).map(([value, label]) => ({
                        value,
                        label,
                      }))}
                    />
                    <Input
                      label="Label"
                      value={n.label ?? ""}
                      disabled={readOnly}
                      maxLength={80}
                      onChange={(e) => setNode(i, { ...n, label: e.target.value })}
                    />
                    <div className="flex gap-1">
                      <Checkbox
                        label="First step"
                        checked={draft.start === n.key}
                        disabled={readOnly}
                        onChange={() => update({ ...draft, start: n.key })}
                      />
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-label={`Move ${n.key} up`}
                        leadingIcon={<ArrowUp size={14} />}
                        disabled={readOnly || i === 0}
                        onClick={() => {
                          const a = [...draft.nodes];
                          [a[i - 1], a[i]] = [a[i]!, a[i - 1]!];
                          update({ ...draft, nodes: a });
                        }}
                      />
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-label={`Move ${n.key} down`}
                        leadingIcon={<ArrowDown size={14} />}
                        disabled={readOnly || i === draft.nodes.length - 1}
                        onClick={() => {
                          const a = [...draft.nodes];
                          [a[i + 1], a[i]] = [a[i]!, a[i + 1]!];
                          update({ ...draft, nodes: a });
                        }}
                      />
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-label={`Delete ${n.key}`}
                        leadingIcon={<Trash2 size={14} />}
                        disabled={readOnly}
                        onClick={() =>
                          update({ ...draft, nodes: draft.nodes.filter((_, k) => k !== i) })
                        }
                      />
                    </div>
                  </div>
                  <NodeConfig
                    node={n}
                    cat={cat.data!}
                    disabled={readOnly}
                    onChange={(x) => setNode(i, x)}
                  />
                  {EXITS[n.type]?.length ? (
                    <div className="mt-2 grid gap-2 sm:grid-cols-3">
                      {EXITS[n.type]!.map((ex) => (
                        <Select
                          key={ex}
                          label={`Then (${ex})`}
                          value={n.next?.[ex] ?? ""}
                          disabled={readOnly}
                          onChange={(e) =>
                            setNode(i, {
                              ...n,
                              next: { ...n.next, [ex]: e.target.value || undefined },
                            })
                          }
                          options={[
                            { value: "", label: ex === "missing" ? "(same as false)" : "Choose…" },
                            ...keys.filter((k) => k !== n.key).map((k) => ({ value: k, label: k })),
                          ]}
                        />
                      ))}
                    </div>
                  ) : null}
                </li>
              ))}
            </ol>
            {!readOnly ? (
              <Button
                className="mt-2"
                size="sm"
                variant="secondary"
                leadingIcon={<Plus size={14} />}
                onClick={() =>
                  update({
                    ...draft,
                    nodes: [
                      ...draft.nodes,
                      { key: `step${draft.nodes.length + 1}`, type: "action", next: {} },
                    ],
                  })
                }
              >
                Add step
              </Button>
            ) : null}
          </Panel>
        </div>
        <div className="flex flex-col gap-4">
          <Panel title="Validation">
            {d.validation.errors.length === 0 ? (
              <p className="text-sm text-green-700 dark:text-green-400">
                No errors in the saved draft.
              </p>
            ) : null}
            <ul className="flex flex-col gap-1 text-sm">
              {d.validation.errors.map((e, k) => (
                <li key={`e${k}`} className="text-red-700 dark:text-red-400">
                  ✗ {e}
                </li>
              ))}
              {d.validation.warnings.map((e, k) => (
                <li key={`w${k}`} className="text-amber-700 dark:text-amber-300">
                  ! {e}
                </li>
              ))}
            </ul>
            {d.validation.sensitive.length ? (
              <div className="mt-2">
                <p className="text-sm font-semibold">Sensitive actions</p>
                <ul className="list-disc pl-4 text-sm">
                  {d.validation.sensitive.map((s) => (
                    <li key={s}>{s}</li>
                  ))}
                </ul>
                <Checkbox
                  label="I reviewed these sensitive actions"
                  checked={confirmSensitive}
                  onChange={(e) => setConfirmSensitive(e.target.checked)}
                />
              </div>
            ) : null}
            {can.publish ? (
              <Button
                className="mt-3"
                leadingIcon={<Send size={14} />}
                disabledReason={
                  saved !== "saved"
                    ? "Wait for the draft to save."
                    : d.validation.errors.length
                      ? "Fix the errors first."
                      : undefined
                }
                onClick={() =>
                  act(
                    wf.publish(id, { revision: rev, confirm_sensitive: confirmSensitive }),
                    "Published as a new version.",
                  )
                }
              >
                Publish
              </Button>
            ) : null}
          </Panel>
          <TestPanel id={id} cat={cat.data} draft={draft} />
          <Panel title="Versions">
            <ul className="flex flex-col gap-1 text-sm">
              {d.versions.map((v) => (
                <li key={v.id} className="flex items-center gap-2">
                  v{v.number} · {new Date(v.published_at).toLocaleString()} ·{" "}
                  {v.published_by ?? "—"}
                  {can.publish && v.id !== d.published_version?.id ? (
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() =>
                        act(
                          wf.publish(id, { from_version: v.id, confirm_sensitive: true }),
                          `Rolled back to v${v.number} (as a new version).`,
                        )
                      }
                    >
                      Roll back
                    </Button>
                  ) : null}
                </li>
              ))}
              {d.versions.length === 0 ? <li className="text-panel-muted">None yet.</li> : null}
            </ul>
          </Panel>
          {draft.trigger.type === "webhook" ? <WebhookPanel id={id} d={d} /> : null}
          {d.schedule ? (
            <Panel title="Schedule">
              <p className="text-sm">
                Next run:{" "}
                {d.schedule.next_run_at
                  ? new Date(d.schedule.next_run_at).toLocaleString()
                  : "none"}{" "}
                ({d.schedule.enabled ? "on" : "off"})
              </p>
            </Panel>
          ) : null}
        </div>
      </div>
    </div>
  );
}

function TriggerEditor({
  draft,
  cat,
  disabled,
  onChange,
}: {
  draft: WfDefinition;
  cat: WfCatalog;
  disabled: boolean;
  onChange: (d: WfDefinition) => void;
}) {
  const tr = draft.trigger;
  const set = (patch: Partial<WfDefinition["trigger"]>) =>
    onChange({ ...draft, trigger: { ...tr, ...patch } });
  const sch = (tr.schedule ?? {
    kind: "daily",
    time: "09:00",
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
  }) as Record<string, unknown>;
  const fields = cat.triggers.find((x) => x.event === tr.event)?.fields ?? [];
  const leaf = asLeaf(tr.filter);
  return (
    <Panel title="Trigger">
      <div className="grid gap-2 sm:grid-cols-3">
        <Select
          label="Starts when"
          value={tr.type}
          disabled={disabled}
          onChange={(e) => set({ type: e.target.value })}
          options={[
            { value: "event", label: "An event happens" },
            { value: "schedule", label: "On a schedule" },
            { value: "webhook", label: "A signed webhook arrives" },
            { value: "manual", label: "Someone runs it" },
          ]}
        />
        {tr.type === "event" ? (
          <Select
            label="Event"
            value={tr.event ?? ""}
            disabled={disabled}
            onChange={(e) => set({ event: e.target.value })}
            options={[
              { value: "", label: "Choose…" },
              ...cat.triggers.map((x) => ({ value: x.event, label: `${x.label} (${x.module})` })),
            ]}
          />
        ) : null}
        {tr.type === "schedule" ? (
          <>
            <Select
              label="Repeats"
              value={String(sch.kind)}
              disabled={disabled}
              onChange={(e) => set({ schedule: { ...sch, kind: e.target.value } })}
              options={["once", "daily", "weekly", "monthly"].map((v) => ({ value: v, label: v }))}
            />
            <Input
              label="Time (HH:MM)"
              value={String(sch.time ?? "")}
              disabled={disabled}
              onChange={(e) => set({ schedule: { ...sch, time: e.target.value } })}
            />
            <Input
              label="Time zone"
              value={String(sch.timezone ?? "")}
              disabled={disabled}
              onChange={(e) => set({ schedule: { ...sch, timezone: e.target.value } })}
            />
            {sch.kind === "once" ? (
              <Input
                label="Date"
                type="date"
                value={String(sch.date ?? "")}
                disabled={disabled}
                onChange={(e) => set({ schedule: { ...sch, date: e.target.value } })}
              />
            ) : null}
            {sch.kind === "weekly" ? (
              <Input
                label="Weekdays (mon,tue…)"
                value={((sch.weekdays as string[]) ?? []).join(",")}
                disabled={disabled}
                onChange={(e) =>
                  set({
                    schedule: {
                      ...sch,
                      weekdays: e.target.value
                        .split(",")
                        .map((s) => s.trim())
                        .filter(Boolean),
                    },
                  })
                }
              />
            ) : null}
            {sch.kind === "monthly" ? (
              <Input
                label="Day of month"
                type="number"
                min={1}
                max={28}
                value={Number(sch.day ?? 1)}
                disabled={disabled}
                onChange={(e) => set({ schedule: { ...sch, day: Number(e.target.value) } })}
              />
            ) : null}
          </>
        ) : null}
      </div>
      {tr.type !== "schedule" ? (
        <div className="mt-2 grid gap-2 sm:grid-cols-3">
          <Select
            label="Only when (field)"
            value={leaf.field}
            disabled={disabled}
            onChange={(e) =>
              set({ filter: e.target.value ? { ...leaf, field: e.target.value } : null })
            }
            options={[
              { value: "", label: "Always" },
              ...(fields.length ? fields : ["status", "source"]).map((f) => ({
                value: `record.${f}`,
                label: f,
              })),
            ]}
          />
          {leaf.field ? (
            <>
              <Select
                label="Operator"
                value={leaf.op}
                disabled={disabled}
                onChange={(e) => set({ filter: { ...leaf, op: e.target.value } })}
                options={cat.operators.map((o) => ({ value: o, label: o.replace("_", " ") }))}
              />
              <Input
                label="Value"
                value={String(leaf.value ?? "")}
                disabled={disabled}
                onChange={(e) => set({ filter: { ...leaf, value: e.target.value } })}
              />
            </>
          ) : null}
        </div>
      ) : null}
    </Panel>
  );
}

function NodeConfig({
  node,
  cat,
  disabled,
  onChange,
}: {
  node: WfNode;
  cat: WfCatalog;
  disabled: boolean;
  onChange: (n: WfNode) => void;
}) {
  if (node.type === "condition") {
    const l = asLeaf(node.condition);
    return (
      <div className="mt-2 grid gap-2 sm:grid-cols-3">
        <Input
          label="Field (e.g. record.status)"
          value={l.field}
          disabled={disabled}
          onChange={(e) => onChange({ ...node, condition: { ...l, field: e.target.value } })}
        />
        <Select
          label="Operator"
          value={l.op}
          disabled={disabled}
          onChange={(e) => onChange({ ...node, condition: { ...l, op: e.target.value } })}
          options={cat.operators.map((o) => ({ value: o, label: o.replace("_", " ") }))}
        />
        <Input
          label="Value"
          value={String(l.value ?? "")}
          disabled={disabled}
          onChange={(e) => onChange({ ...node, condition: { ...l, value: e.target.value } })}
        />
      </div>
    );
  }
  if (node.type === "action") {
    const a = cat.actions.find((x) => x.key === node.action);
    const cfg = node.config ?? {};
    const setCfg = (k: string, v: unknown) => onChange({ ...node, config: { ...cfg, [k]: v } });
    return (
      <div className="mt-2 grid gap-2 sm:grid-cols-3">
        <Select
          label="Action"
          value={node.action ?? ""}
          disabled={disabled}
          onChange={(e) => onChange({ ...node, action: e.target.value, config: {} })}
          options={[
            { value: "", label: "Choose…" },
            ...cat.actions.map((x) => ({
              value: x.key,
              label: `${x.category}: ${x.label}${x.sensitive ? " (sensitive)" : ""}`,
            })),
          ]}
        />
        {a
          ? Object.entries(a.config).map(([k, kind]) =>
              kind === "recipient" ? (
                <Select
                  key={k}
                  label="Recipient"
                  value={String((cfg.recipient as { type?: string })?.type ?? "")}
                  disabled={disabled}
                  onChange={(e) =>
                    setCfg(
                      "recipient",
                      e.target.value === "permission"
                        ? { type: "permission", permission: "workflow.approve" }
                        : { type: e.target.value },
                    )
                  }
                  options={[
                    { value: "", label: "Choose…" },
                    { value: "lead_owner", label: "The lead's owner" },
                    { value: "permission", label: "Everyone who can approve workflows" },
                  ]}
                />
              ) : kind === "hours" ? (
                <Input
                  key={k}
                  label={`${k.replace("_", " ")}`}
                  type="number"
                  min={1}
                  value={Number(cfg[k] ?? 24)}
                  disabled={disabled}
                  onChange={(e) => setCfg(k, Number(e.target.value))}
                />
              ) : kind === "field_list" ? (
                <Input
                  key={k}
                  label="Fields to send (record.x, comma separated)"
                  value={((cfg[k] as string[]) ?? []).join(",")}
                  disabled={disabled}
                  onChange={(e) =>
                    setCfg(
                      k,
                      e.target.value
                        .split(",")
                        .map((s) => s.trim())
                        .filter(Boolean),
                    )
                  }
                />
              ) : (
                <Input
                  key={k}
                  label={`${k.replace("_", " ")}${kind.includes("template") ? " ({{record.field}} allowed)" : ""}`}
                  value={String(cfg[k] ?? "")}
                  disabled={disabled}
                  onChange={(e) => setCfg(k, e.target.value)}
                />
              ),
            )
          : null}
      </div>
    );
  }
  if (node.type === "delay")
    return (
      <div className="mt-2 max-w-48">
        <Input
          label="Minutes"
          type="number"
          min={1}
          value={node.minutes ?? 60}
          disabled={disabled}
          onChange={(e) => onChange({ ...node, minutes: Number(e.target.value) })}
        />
      </div>
    );
  if (node.type === "approval")
    return (
      <div className="mt-2 grid gap-2 sm:grid-cols-3">
        <Input
          label="Approval title"
          value={node.title ?? ""}
          disabled={disabled}
          onChange={(e) => onChange({ ...node, title: e.target.value })}
        />
        <Input
          label="Expires after (hours)"
          type="number"
          min={1}
          max={336}
          value={node.expires_hours ?? 24}
          disabled={disabled}
          onChange={(e) => onChange({ ...node, expires_hours: Number(e.target.value) })}
        />
      </div>
    );
  if (node.type === "wait_event")
    return (
      <div className="mt-2 grid gap-2 sm:grid-cols-3">
        <Select
          label="Wait for"
          value={node.event ?? ""}
          disabled={disabled}
          onChange={(e) => onChange({ ...node, event: e.target.value })}
          options={[
            { value: "", label: "Choose…" },
            ...cat.triggers.map((x) => ({ value: x.event, label: x.label })),
          ]}
        />
        <Input
          label="Give up after (minutes)"
          type="number"
          min={1}
          value={node.timeout_minutes ?? 1440}
          disabled={disabled}
          onChange={(e) => onChange({ ...node, timeout_minutes: Number(e.target.value) })}
        />
      </div>
    );
  return null;
}

function TestPanel({ id, cat, draft }: { id: string; cat: WfCatalog; draft: WfDefinition }) {
  const { wf, can } = useWorkflows();
  const fields = useMemo(
    () => cat.triggers.find((x) => x.event === draft.trigger.event)?.fields ?? [],
    [cat, draft.trigger.event],
  );
  const [payload, setPayload] = useState("");
  const [out, setOut] = useState<Record<string, unknown> | null>(null);
  const [err, setErr] = useState<string | null>(null);
  if (!can.test) return null;
  const sample = JSON.stringify(
    Object.fromEntries(fields.slice(0, 6).map((f) => [f, ""])),
    null,
    1,
  );
  return (
    <Panel title="Test (no real actions)">
      <label className="flex flex-col gap-1 text-sm">
        <span>Sample data (JSON)</span>
        <textarea
          className="min-h-28 rounded border border-panel-border bg-transparent p-2 font-mono text-xs"
          value={payload || sample}
          onChange={(e) => setPayload(e.target.value)}
        />
      </label>
      <Button
        className="mt-2"
        size="sm"
        leadingIcon={<Play size={14} />}
        onClick={() => {
          setErr(null);
          let data: Record<string, unknown>;
          try {
            data = JSON.parse(payload || sample) as Record<string, unknown>;
          } catch {
            setErr("Sample data is not valid JSON.");
            return;
          }
          wf!
            .test(id, data)
            .then(setOut)
            .catch((e: unknown) => setErr(describeError(e)));
        }}
      >
        Run test
      </Button>
      {err ? <FormAlert tone="error">{err}</FormAlert> : null}
      {out ? (
        <ol className="mt-2 flex flex-col gap-1 text-xs" aria-label="Test trace">
          {out.matched === false ? (
            <li>
              Trigger filter did not match: {JSON.stringify((out.filter as { why?: unknown })?.why)}
            </li>
          ) : null}
          {(
            (out.trace as { key: string; label: string; result: string; detail?: unknown }[]) ?? []
          ).map((s, k) => (
            <li key={k}>
              <span className="font-semibold">{s.label}</span>: {s.result}
              {s.detail ? (
                <span className="text-panel-muted">
                  {" "}
                  —{" "}
                  {typeof s.detail === "string" ? s.detail : JSON.stringify(s.detail).slice(0, 160)}
                </span>
              ) : null}
            </li>
          ))}
        </ol>
      ) : null}
    </Panel>
  );
}

function WebhookPanel({ id, d }: { id: string; d: WfDetail }) {
  const { wf, can } = useWorkflows();
  const [made, setMade] = useState<{ url_path: string; secret: string; signing: string } | null>(
    null,
  );
  return (
    <Panel title="Inbound webhook">
      <p className="text-sm">
        {d.webhook
          ? `Active (token …${d.webhook.token_hint}). Last received: ${d.webhook.last_received_at ? new Date(d.webhook.last_received_at).toLocaleString() : "never"}.`
          : "Not created yet."}
      </p>
      {can.webhooks ? (
        <Button
          className="mt-2"
          size="sm"
          variant="secondary"
          leadingIcon={<Webhook size={14} />}
          onClick={() => wf!.webhook(id).then(setMade)}
        >
          {d.webhook ? "Rotate URL and secret" : "Create webhook"}
        </Button>
      ) : null}
      {made ? (
        <FormAlert tone="success">
          URL: <code className="break-all">{made.url_path}</code>
          <br />
          Secret (shown once): <code className="break-all">{made.secret}</code>
          <br />
          <span className="text-xs">{made.signing}</span>
        </FormAlert>
      ) : null}
    </Panel>
  );
}
