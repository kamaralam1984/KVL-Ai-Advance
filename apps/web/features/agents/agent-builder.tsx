"use client";

import {
  CheckCircle2,
  CircleAlert,
  Copy,
  History,
  MessageSquare,
  Power,
  Rocket,
  Save,
  ShieldCheck,
  Trash2,
  Undo2,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, type ReactNode, useCallback, useState } from "react";

import { Device } from "@/components/device/device";
import { Knob } from "@/components/device/knob";
import {
  Badge,
  Button,
  Checkbox,
  Dialog,
  EmptyState,
  ErrorState,
  Input,
  Panel,
  Select,
  Skeleton,
  Tabs,
} from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import { useResource } from "@/features/crm/use-resource";
import { relativeTime } from "@/features/dashboard/format";
import { useKnowledge } from "@/features/knowledge/use-knowledge";
import { useVoiceStudio } from "@/features/voice-studio/use-voice-studio";
import { ApiError } from "@/lib/api/client";
import type { AgentDetail, AgentDiff, AgentPreview, ValidationReport } from "@/lib/api/contracts";

import { type AgentConfig, STATUS_TONE, lines } from "./types";
import { useAgents } from "./use-agents";

type Section =
  | "identity"
  | "instructions"
  | "personality"
  | "language"
  | "stages"
  | "goals"
  | "knowledge"
  | "tools"
  | "voice"
  | "policy";

export function AgentBuilder({ agentId }: { agentId: string }) {
  const router = useRouter();
  const { tid, agents, can } = useAgents();
  const detail = useResource(
    tid && can.view ? `${tid}:agent:${agentId}` : null,
    useCallback((s: AbortSignal) => agents!.get(agentId, { signal: s }), [agents, agentId]),
  );
  const catalog = useResource(
    tid && can.view ? `${tid}:agent-catalog` : null,
    useCallback((s: AbortSignal) => agents!.catalog({ signal: s }), [agents]),
  );
  const [cfg, setCfg] = useState<AgentConfig | null>(null);
  const [revision, setRevision] = useState(0);
  const [dirty, setDirty] = useState(false);
  const [tab, setTab] = useState<Section>("identity");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [publishOpen, setPublishOpen] = useState(false);
  const [versionsTick, setVersionsTick] = useState(0);

  const [syncedFrom, setSyncedFrom] = useState<AgentDetail | null>(null);

  const sync = useCallback((d: AgentDetail) => {
    setCfg(d.configuration as unknown as AgentConfig);
    setRevision(d.draft_revision);
    setDirty(false);
    setSyncedFrom(d);
  }, []);
  // Adopt freshly loaded server state during render (unless the user has unsaved edits).
  if (detail.data && detail.data !== syncedFrom && !dirty) sync(detail.data);

  if (!can.view) return <EmptyState title="AI agents aren't available for your role" />;
  if (detail.error && !detail.data)
    return (
      <ErrorState
        title="Couldn’t load this agent"
        description={detail.error}
        onRetry={detail.reload}
      />
    );
  if (!detail.data || !cfg) return <Skeleton className="h-96" />;
  const d = detail.data;
  const readOnly = !can.manage || d.status === "archived";
  const set = <K extends keyof AgentConfig>(key: K, value: AgentConfig[K]) => {
    setCfg({ ...cfg, [key]: value });
    setDirty(true);
  };

  async function run(label: string, fn: () => Promise<unknown>) {
    setBusy(label);
    setError(null);
    try {
      await fn();
    } catch (err) {
      setError(
        err instanceof ApiError && err.code === "agent_revision_conflict"
          ? "Someone else saved this agent. Reload to see their changes (your edits are kept on screen)."
          : describeError(err),
      );
    } finally {
      setBusy(null);
    }
  }
  const save = () =>
    run("save", async () => {
      const next = await agents!.save(d.id, revision, cfg as unknown as Record<string, unknown>);
      sync(next);
      detail.reload();
    });
  const validate = () =>
    run("validate", async () => {
      if (dirty) {
        const saved = await agents!.save(d.id, revision, cfg as unknown as Record<string, unknown>);
        sync(saved);
      }
      await agents!.validate(d.id);
      detail.reload();
    });

  const report = d.validation_report;
  const tabs: { id: Section; label: string; content: ReactNode }[] = [
    {
      id: "identity",
      label: "Identity",
      content: <IdentityTab cfg={cfg} set={set} ro={readOnly} />,
    },
    {
      id: "instructions",
      label: "Instructions",
      content: <InstructionsTab cfg={cfg} set={set} ro={readOnly} />,
    },
    {
      id: "personality",
      label: "Personality",
      content: <PersonalityTab cfg={cfg} set={set} ro={readOnly} />,
    },
    {
      id: "language",
      label: "Language",
      content: (
        <LanguageTab cfg={cfg} set={set} ro={readOnly} note={catalog.data?.languages[0]?.status} />
      ),
    },
    { id: "stages", label: "Stages", content: <StagesTab cfg={cfg} set={set} ro={readOnly} /> },
    { id: "goals", label: "Goals & data", content: <GoalsTab cfg={cfg} set={set} ro={readOnly} /> },
    {
      id: "knowledge",
      label: "Knowledge",
      content: <KnowledgeTab cfg={cfg} set={set} ro={readOnly} />,
    },
    {
      id: "tools",
      label: "Tools",
      content: (
        <p className="text-sm text-panel-muted">
          {catalog.data?.tools_note ?? "No tools are available yet."}
        </p>
      ),
    },
    {
      id: "voice",
      label: "Voice",
      content: <VoiceTab cfg={cfg} set={set} ro={readOnly} />,
    },
    {
      id: "policy",
      label: "Policy & handoff",
      content: (
        <PolicyTab
          cfg={cfg}
          set={set}
          ro={readOnly}
          handoffNote={catalog.data?.handoff_actions[0]?.note}
        />
      ),
    },
  ];

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
      <div className="flex flex-col gap-4">
        <Panel title={d.name}>
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <Badge tone={STATUS_TONE[d.status] ?? "neutral"}>{d.status}</Badge>
            {d.published_version_number ? (
              <Badge tone="info">Live v{d.published_version_number}</Badge>
            ) : null}
            {dirty ? <Badge tone="warning">Unsaved changes</Badge> : null}
            <Button
              size="sm"
              leadingIcon={<Save size={14} />}
              loading={busy === "save"}
              disabledReason={readOnly ? "Read-only." : dirty ? undefined : "No changes to save."}
              onClick={save}
            >
              Save draft
            </Button>
            <Button
              size="sm"
              variant="secondary"
              leadingIcon={<ShieldCheck size={14} />}
              loading={busy === "validate"}
              disabledReason={readOnly ? "Read-only." : undefined}
              onClick={validate}
            >
              Validate
            </Button>
            <Button
              size="sm"
              variant="secondary"
              leadingIcon={<Rocket size={14} />}
              disabledReason={
                !can.publish
                  ? "Publishing needs the agents publish permission."
                  : dirty
                    ? "Save and validate first."
                    : !d.validated_current_draft
                      ? "Validate the current draft first."
                      : report?.status === "blocked"
                        ? "Fix the blocked checks first."
                        : undefined
              }
              onClick={() => setPublishOpen(true)}
            >
              Publish
            </Button>
          </div>
          <Tabs
            label="Agent configuration"
            items={tabs}
            value={tab}
            onValueChange={(id) => setTab(id as Section)}
          />
          {error ? <FormAlert tone="error">{error}</FormAlert> : null}
        </Panel>
        <Lifecycle
          d={d}
          readOnly={!can.manage}
          onChanged={detail.reload}
          onDeleted={() => router.push("/agents")}
        />
      </div>
      <div className="flex flex-col gap-4">
        <ValidationPanel report={report} current={d.validated_current_draft} />
        <PreviewPanel
          agentId={d.id}
          disabledReason={
            !can.manage
              ? "Preview needs the agents manage permission."
              : dirty
                ? "Save the draft to preview it."
                : undefined
          }
        />
        <VersionsPanel
          agentId={d.id}
          canPublish={can.publish && d.status !== "archived"}
          tick={versionsTick}
          onRolledBack={() => {
            detail.reload();
            setDirty(false);
          }}
        />
      </div>
      <PublishDialog
        open={publishOpen}
        onClose={() => setPublishOpen(false)}
        d={d}
        onPublished={() => {
          setPublishOpen(false);
          detail.reload();
          setVersionsTick((n) => n + 1);
        }}
      />
    </div>
  );
}

// ------------------------------------------------------------------ field helpers

type SetFn = <K extends keyof AgentConfig>(key: K, value: AgentConfig[K]) => void;
type TabProps = { cfg: AgentConfig; set: SetFn; ro: boolean };

function Area({
  label,
  value,
  onChange,
  ro,
  max,
  hint,
  rows = 3,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  ro: boolean;
  max: number;
  hint?: string;
  rows?: number;
}) {
  const id = `f-${label.replace(/\W+/g, "-").toLowerCase()}`;
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="text-[13px] font-medium">
        {label}
      </label>
      <textarea
        id={id}
        value={value}
        readOnly={ro}
        maxLength={max}
        rows={rows}
        onChange={(e) => onChange(e.target.value)}
        className="w-full rounded-[var(--radius-sm)] border border-panel-border bg-panel-surface p-2.5 text-sm"
        aria-describedby={hint ? `${id}-hint` : undefined}
      />
      <p id={hint ? `${id}-hint` : undefined} className="text-xs text-panel-muted">
        {hint ? `${hint} · ` : ""}
        {value.length}/{max}
      </p>
    </div>
  );
}

function IdentityTab({ cfg, set, ro }: TabProps) {
  const i = cfg.identity;
  const up = (k: keyof AgentConfig["identity"], v: string) => set("identity", { ...i, [k]: v });
  return (
    <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
      <Input
        label="Name callers hear"
        value={i.agent_name}
        readOnly={ro}
        maxLength={60}
        onChange={(e) => up("agent_name", e.target.value)}
      />
      <Input
        label="Business / brand"
        value={i.business_name}
        readOnly={ro}
        maxLength={200}
        onChange={(e) => up("business_name", e.target.value)}
      />
      <Input
        label="Role"
        hint="e.g. Sales assistant, appointment desk"
        value={i.role}
        readOnly={ro}
        maxLength={200}
        onChange={(e) => up("role", e.target.value)}
      />
      <Input
        label="Audience"
        value={i.audience}
        readOnly={ro}
        maxLength={200}
        onChange={(e) => up("audience", e.target.value)}
      />
      <div className="md:col-span-2">
        <Area
          label="Objective"
          value={i.objective}
          onChange={(v) => up("objective", v)}
          ro={ro}
          max={600}
        />
      </div>
      <div className="md:col-span-2">
        <Area
          label="About the business"
          value={i.organization_context}
          onChange={(v) => up("organization_context", v)}
          ro={ro}
          max={600}
        />
      </div>
      <div className="md:col-span-2">
        <Area
          label="AI disclosure (spoken first, required)"
          hint="Must say the caller is speaking with an AI"
          value={i.disclosure}
          onChange={(v) => up("disclosure", v)}
          ro={ro}
          max={300}
          rows={2}
        />
      </div>
    </div>
  );
}

function InstructionsTab({ cfg, set, ro }: TabProps) {
  const ins = cfg.instructions;
  const up = (k: keyof AgentConfig["instructions"], v: string) =>
    set("instructions", { ...ins, [k]: v });
  return (
    <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
      <Area
        label="Opening"
        value={ins.opening}
        onChange={(v) => up("opening", v)}
        ro={ro}
        max={600}
      />
      <Area
        label="Question strategy"
        value={ins.question_strategy}
        onChange={(v) => up("question_strategy", v)}
        ro={ro}
        max={600}
      />
      <div className="md:col-span-2">
        <Area
          label="Conversation flow"
          value={ins.flow}
          onChange={(v) => up("flow", v)}
          ro={ro}
          max={1500}
          rows={4}
        />
      </div>
      <Area
        label="Information to gather"
        value={ins.information_goals}
        onChange={(v) => up("information_goals", v)}
        ro={ro}
        max={600}
      />
      <Area
        label="Closing"
        value={ins.closing}
        onChange={(v) => up("closing", v)}
        ro={ro}
        max={600}
      />
      <Area
        label="Boundaries (what not to do)"
        value={ins.boundaries}
        onChange={(v) => up("boundaries", v)}
        ro={ro}
        max={1500}
      />
      <Area
        label="When unsure"
        value={ins.fallback}
        onChange={(v) => up("fallback", v)}
        ro={ro}
        max={600}
      />
      <Select
        label="Reply length"
        value={ins.response_length}
        disabled={ro}
        onChange={(e) => up("response_length", e.target.value)}
        options={[
          { value: "short", label: "Short (1–2 sentences)" },
          { value: "medium", label: "Medium (2–4 sentences)" },
        ]}
      />
      <div className="md:col-span-2">
        <Area
          label="Advanced notes (optional)"
          hint="Added below the structured sections. Cannot change platform rules, consent, opt-out or disclosure"
          value={ins.advanced}
          onChange={(v) => up("advanced", v)}
          ro={ro}
          max={2000}
          rows={4}
        />
      </div>
    </div>
  );
}

function PersonalityTab({ cfg, set, ro }: TabProps) {
  const p = cfg.personality;
  const sel = (
    k: "formality" | "verbosity" | "energy" | "directness" | "empathy",
    label: string,
    opts: [string, string][],
  ) => (
    <Select
      label={label}
      value={p[k]}
      disabled={ro}
      onChange={(e) => set("personality", { ...p, [k]: e.target.value })}
      options={opts.map(([value, l]) => ({ value, label: l }))}
    />
  );
  return (
    <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
      {sel("formality", "Formality", [
        ["formal", "Formal"],
        ["balanced", "Balanced"],
        ["casual", "Casual"],
      ])}
      {sel("verbosity", "Detail", [
        ["concise", "Concise"],
        ["balanced", "Balanced"],
        ["explanatory", "Explanatory"],
      ])}
      {sel("energy", "Energy", [
        ["calm", "Calm"],
        ["warm", "Warm"],
        ["enthusiastic", "Enthusiastic (no exaggeration)"],
      ])}
      {sel("directness", "Approach", [
        ["direct", "Direct"],
        ["balanced", "Balanced"],
        ["consultative", "Consultative"],
      ])}
      {sel("empathy", "Empathy", [
        ["standard", "Standard"],
        ["high", "High"],
      ])}
      <div className="flex flex-col gap-2 pt-6">
        <Checkbox
          label="Light humour allowed"
          checked={p.humor}
          disabled={ro}
          onChange={(e) => set("personality", { ...p, humor: e.target.checked })}
        />
        <Checkbox
          label="Use the caller's first name when known"
          checked={p.use_customer_name}
          disabled={ro}
          onChange={(e) => set("personality", { ...p, use_customer_name: e.target.checked })}
        />
      </div>
      <p className="text-xs text-panel-muted md:col-span-2">
        Each choice maps to a fixed, reviewed instruction sent to the model; see the compiled
        preview.
      </p>
    </div>
  );
}

function LanguageTab({ cfg, set, ro, note }: TabProps & { note?: string }) {
  const l = cfg.language;
  const toggle = (code: "en" | "hi" | "multi", on: boolean) =>
    set("language", {
      ...l,
      allowed: on ? [...new Set([...l.allowed, code])] : l.allowed.filter((x) => x !== code),
    });
  return (
    <div className="flex flex-col gap-3">
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        <Select
          label="Primary language"
          value={l.primary}
          disabled={ro}
          onChange={(e) =>
            set("language", { ...l, primary: e.target.value as AgentConfig["language"]["primary"] })
          }
          options={[
            { value: "multi", label: "Hindi + English (Hinglish)" },
            { value: "hi", label: "Hindi" },
            { value: "en", label: "English" },
          ]}
        />
        <Select
          label="Switching"
          value={l.switching}
          disabled={ro}
          onChange={(e) =>
            set("language", {
              ...l,
              switching: e.target.value as AgentConfig["language"]["switching"],
            })
          }
          options={[
            { value: "follow_caller", label: "Follow the caller's language" },
            { value: "stay_primary", label: "Always use the primary language" },
          ]}
        />
      </div>
      <fieldset className="flex flex-wrap gap-4">
        <legend className="mb-1 text-[13px] font-medium">Allowed languages</legend>
        <Checkbox
          label="English"
          checked={l.allowed.includes("en")}
          disabled={ro}
          onChange={(e) => toggle("en", e.target.checked)}
        />
        <Checkbox
          label="Hindi"
          checked={l.allowed.includes("hi")}
          disabled={ro}
          onChange={(e) => toggle("hi", e.target.checked)}
        />
      </fieldset>
      <p className="text-xs text-panel-muted">
        Only languages available on the platform are offered ({note ?? "live quality check pending"}
        ).
      </p>
    </div>
  );
}

function StagesTab({ cfg, set, ro }: TabProps) {
  const up = (i: number, patch: Partial<AgentConfig["stages"][number]>) =>
    set(
      "stages",
      cfg.stages.map((s, j) => (j === i ? { ...s, ...patch } : s)),
    );
  return (
    <div className="flex flex-col gap-3">
      <p className="text-xs text-panel-muted">
        A guide, not a script: the agent still answers questions, handles interruptions and lets
        callers leave.
      </p>
      {cfg.stages.map((s, i) => (
        <fieldset
          key={i}
          className="grid grid-cols-1 gap-2 rounded-[var(--radius-md)] border border-panel-border p-3 md:grid-cols-2"
        >
          <legend className="px-1 text-xs font-medium">Stage {i + 1}</legend>
          <Input
            label="Title"
            value={s.title}
            readOnly={ro}
            maxLength={80}
            onChange={(e) =>
              up(i, {
                title: e.target.value,
                key:
                  s.key ||
                  e.target.value
                    .toLowerCase()
                    .replace(/[^a-z0-9]+/g, "_")
                    .replace(/^_|_$/g, "")
                    .slice(0, 30) ||
                  "stage",
              })
            }
          />
          <Input
            label="Done when"
            value={s.completion}
            readOnly={ro}
            maxLength={200}
            onChange={(e) => up(i, { completion: e.target.value })}
          />
          <Area
            label={`Stage ${i + 1} purpose`}
            value={s.purpose}
            onChange={(v) => up(i, { purpose: v })}
            ro={ro}
            max={600}
            rows={2}
          />
          <Area
            label={`Stage ${i + 1} questions (one per line)`}
            value={lines.toText(s.questions)}
            onChange={(v) => up(i, { questions: lines.fromText(v).slice(0, 8) })}
            ro={ro}
            max={1600}
            rows={2}
          />
          <div className="flex items-center justify-between md:col-span-2">
            <Checkbox
              label="Can be skipped"
              checked={s.skippable}
              disabled={ro}
              onChange={(e) => up(i, { skippable: e.target.checked })}
            />
            <Button
              size="sm"
              variant="ghost"
              disabledReason={ro ? "Read-only." : undefined}
              onClick={() =>
                set(
                  "stages",
                  cfg.stages.filter((_, j) => j !== i),
                )
              }
            >
              Remove
            </Button>
          </div>
        </fieldset>
      ))}
      <Button
        size="sm"
        variant="secondary"
        disabledReason={
          ro ? "Read-only." : cfg.stages.length >= 12 ? "At most 12 stages." : undefined
        }
        onClick={() =>
          set("stages", [
            ...cfg.stages,
            {
              key: `stage_${cfg.stages.length + 1}`,
              title: `Stage ${cfg.stages.length + 1}`,
              purpose: "",
              questions: [],
              completion: "",
              skippable: true,
            },
          ])
        }
      >
        Add stage
      </Button>
    </div>
  );
}

function GoalsTab({ cfg, set, ro }: TabProps) {
  const g = cfg.goals;
  const upField = (i: number, patch: Partial<AgentConfig["goals"]["fields"][number]>) =>
    set("goals", { ...g, fields: g.fields.map((f, j) => (j === i ? { ...f, ...patch } : f)) });
  return (
    <div className="flex flex-col gap-3">
      <Area
        label="Primary goal"
        value={g.primary}
        onChange={(v) => set("goals", { ...g, primary: v })}
        ro={ro}
        max={600}
        rows={2}
      />
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        <Area
          label="Secondary goals (one per line)"
          value={lines.toText(g.secondary)}
          onChange={(v) => set("goals", { ...g, secondary: lines.fromText(v).slice(0, 5) })}
          ro={ro}
          max={1000}
        />
        <Area
          label="Qualification criteria (one per line)"
          value={lines.toText(g.qualification)}
          onChange={(v) => set("goals", { ...g, qualification: lines.fromText(v).slice(0, 10) })}
          ro={ro}
          max={2000}
        />
      </div>
      <p className="text-xs text-panel-muted">
        Data to collect. Sensitive data (cards, bank, OTPs, passwords, IDs) is blocked by
        validation.
      </p>
      {g.fields.map((f, i) => (
        <div
          key={i}
          className="grid grid-cols-1 items-end gap-2 rounded-[var(--radius-md)] border border-panel-border p-3 sm:grid-cols-[1fr_9rem_auto]"
        >
          <Input
            label={`Field ${i + 1} label`}
            value={f.label}
            readOnly={ro}
            maxLength={80}
            onChange={(e) =>
              upField(i, {
                label: e.target.value,
                key:
                  e.target.value
                    .toLowerCase()
                    .replace(/[^a-z0-9]+/g, "_")
                    .replace(/^_|_$/g, "")
                    .slice(0, 40) || "field",
              })
            }
          />
          <Select
            label="Type"
            value={f.type}
            disabled={ro}
            onChange={(e) => upField(i, { type: e.target.value as typeof f.type })}
            options={["text", "number", "boolean", "date", "choice"].map((x) => ({
              value: x,
              label: x,
            }))}
          />
          <Button
            size="sm"
            variant="ghost"
            disabledReason={ro ? "Read-only." : undefined}
            onClick={() => set("goals", { ...g, fields: g.fields.filter((_, j) => j !== i) })}
          >
            Remove
          </Button>
          {f.type === "choice" ? (
            <div className="sm:col-span-3">
              <Input
                label="Choices (comma-separated)"
                value={f.choices.join(", ")}
                readOnly={ro}
                onChange={(e) =>
                  upField(i, {
                    choices: e.target.value
                      .split(",")
                      .map((x) => x.trim())
                      .filter(Boolean)
                      .slice(0, 20),
                  })
                }
              />
            </div>
          ) : null}
          <div className="flex gap-4 sm:col-span-3">
            <Checkbox
              label="Required"
              checked={f.required}
              disabled={ro}
              onChange={(e) => upField(i, { required: e.target.checked })}
            />
            <Checkbox
              label="Read back to confirm"
              checked={f.confirm}
              disabled={ro}
              onChange={(e) => upField(i, { confirm: e.target.checked })}
            />
          </div>
        </div>
      ))}
      <Button
        size="sm"
        variant="secondary"
        disabledReason={
          ro ? "Read-only." : g.fields.length >= 20 ? "At most 20 fields." : undefined
        }
        onClick={() =>
          set("goals", {
            ...g,
            fields: [
              ...g.fields,
              {
                key: `field_${g.fields.length + 1}`,
                label: `Field ${g.fields.length + 1}`,
                type: "text",
                choices: [],
                required: false,
                confirm: false,
              },
            ],
          })
        }
      >
        Add data field
      </Button>
    </div>
  );
}

function KnowledgeTab({ cfg, set, ro }: TabProps) {
  const { tid, kb, can } = useKnowledge();
  const cols = useResource(
    tid && can.view ? `${tid}:kb-collections:active` : null,
    useCallback((s: AbortSignal) => kb!.collections("active", { signal: s }), [kb]),
  );
  const k = cfg.knowledge;
  if (!can.view)
    return (
      <p className="text-sm text-panel-muted">
        You don’t have knowledge access, so collections cannot be chosen here.
      </p>
    );
  return (
    <div className="flex flex-col gap-3">
      {!cols.data ? (
        <Skeleton className="h-16" />
      ) : cols.data.length === 0 ? (
        <p className="text-sm text-panel-muted">
          No active knowledge collections yet. Create one under AI Brain.
        </p>
      ) : (
        <fieldset className="flex flex-col gap-1.5">
          <legend className="mb-1 text-[13px] font-medium">Collections the agent may cite</legend>
          {cols.data.map((c) => (
            <Checkbox
              key={c.id}
              label={`${c.name} (${c.chunks} passages)`}
              checked={k.collection_ids.includes(c.id)}
              disabled={ro}
              onChange={(e) =>
                set("knowledge", {
                  ...k,
                  collection_ids: e.target.checked
                    ? [...k.collection_ids, c.id]
                    : k.collection_ids.filter((x) => x !== c.id),
                })
              }
            />
          ))}
        </fieldset>
      )}
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        <Select
          label="Passages per answer"
          value={String(k.max_evidence)}
          disabled={ro}
          onChange={(e) => set("knowledge", { ...k, max_evidence: Number(e.target.value) })}
          options={[1, 2, 3, 4].map((n) => ({ value: String(n), label: String(n) }))}
        />
        <Select
          label="When the knowledge has no answer"
          value={k.no_answer}
          disabled={ro}
          onChange={(e) =>
            set("knowledge", { ...k, no_answer: e.target.value as typeof k.no_answer })
          }
          options={[
            { value: "say_unknown_offer_followup", label: "Say so and offer a team follow-up" },
            { value: "say_unknown", label: "Say so" },
          ]}
        />
      </div>
    </div>
  );
}

function VoiceTab({ cfg, set, ro }: TabProps) {
  const { tid, vs, can } = useVoiceStudio();
  const list = useResource(
    tid && can.view ? `${tid}:voice-bindable` : null,
    useCallback((s: AbortSignal) => vs!.bindable({ signal: s }), [vs]),
  );
  const binding = cfg.voice ?? { profile_id: null, version_id: null };
  if (!can.view)
    return (
      <p className="text-sm text-panel-muted">
        You don’t have Voice Studio access, so a voice profile cannot be chosen here.
      </p>
    );
  const current = list.data?.find((b) => b.profile_id === binding.profile_id);
  const stale = current && binding.version_id && current.version_id !== binding.version_id;
  return (
    <div className="flex flex-col gap-3">
      {!list.data ? (
        <Skeleton className="h-16" />
      ) : (
        <Select
          label="Voice profile (published)"
          value={binding.profile_id ?? ""}
          disabled={ro}
          onChange={(e) => {
            const b = list.data?.find((x) => x.profile_id === e.target.value);
            set(
              "voice",
              b
                ? { profile_id: b.profile_id, version_id: b.version_id }
                : { profile_id: null, version_id: null },
            );
          }}
          options={[
            { value: "", label: "None: choose the voice when placing each call" },
            ...(binding.profile_id && !current
              ? [{ value: binding.profile_id, label: "Bound profile (no longer published)" }]
              : []),
            ...list.data.map((b) => ({
              value: b.profile_id,
              label: `${b.name} · ${b.voice_name || "voice"} · v${b.version_number}`,
            })),
          ]}
        />
      )}
      {binding.profile_id ? (
        <p className="text-sm">
          Pinned to version{" "}
          <span className="font-mono">
            {binding.version_id ? binding.version_id.slice(0, 8) : "—"}
          </span>
          {current && !stale ? ` (v${current.version_number}, the current one)` : ""}. Publishing
          this agent freezes this voice version; later voice changes need a new agent version.
        </p>
      ) : null}
      {stale ? (
        <div className="flex flex-wrap items-center gap-2 text-sm text-warning-ink">
          A newer version (v{current.version_number}) of this voice is published.
          <Button
            size="sm"
            variant="secondary"
            disabledReason={ro ? "Read-only." : undefined}
            onClick={() =>
              set("voice", { profile_id: current.profile_id, version_id: current.version_id })
            }
          >
            Use v{current.version_number}
          </Button>
        </div>
      ) : null}
      <p className="text-xs text-panel-muted">
        Create and publish voice profiles in the{" "}
        <Link className="underline" href="/voice-studio">
          Voice Studio
        </Link>
        . If the bound profile is disabled, calls with this agent are refused (no fallback voice).
      </p>
    </div>
  );
}

function PolicyTab({ cfg, set, ro, handoffNote }: TabProps & { handoffNote?: string }) {
  const p = cfg.policy;
  const h = cfg.handoff;
  const setP =
    (k: "max_duration_s" | "max_silence_prompts" | "misunderstanding_threshold") => (v: number) =>
      set("policy", { ...p, [k]: v });
  const mmss = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
  return (
    <div className="flex flex-col gap-3">
      <Device title="Call limits" subtitle="Enforced by the engine on every call with this agent.">
        <div className="grid grid-cols-1 justify-items-center gap-4 sm:grid-cols-3">
          <Knob
            label="Max length"
            value={p.max_duration_s}
            min={60}
            max={1800}
            step={30}
            defaultValue={600}
            onChange={setP("max_duration_s")}
            format={mmss}
            minLabel="1 min"
            maxLabel="30 min"
            disabled={ro}
          />
          <Knob
            label="Silence re-prompts"
            value={p.max_silence_prompts}
            min={0}
            max={5}
            step={1}
            defaultValue={2}
            onChange={setP("max_silence_prompts")}
            format={(v) => (v === 0 ? "None" : `${v}×`)}
            minLabel="0"
            maxLabel="5"
            disabled={ro}
          />
          <Knob
            label="Handoff after"
            value={p.misunderstanding_threshold}
            min={1}
            max={5}
            step={1}
            defaultValue={3}
            onChange={setP("misunderstanding_threshold")}
            format={(v) => `${v} miss${v === 1 ? "" : "es"}`}
            minLabel="1"
            maxLabel="5"
            disabled={ro}
          />
        </div>
      </Device>
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        <Area
          label="Allowed topics (one per line)"
          value={lines.toText(p.allowed_topics)}
          onChange={(v) => set("policy", { ...p, allowed_topics: lines.fromText(v).slice(0, 15) })}
          ro={ro}
          max={3000}
        />
        <Area
          label="Prohibited topics (one per line)"
          value={lines.toText(p.prohibited_topics)}
          onChange={(v) =>
            set("policy", { ...p, prohibited_topics: lines.fromText(v).slice(0, 15) })
          }
          ro={ro}
          max={3000}
        />
      </div>
      <p className="text-xs text-panel-muted">
        Opt-out, do-not-call, consent and the AI disclosure are enforced by the platform and cannot
        be turned off here.
      </p>
      <fieldset className="flex flex-col gap-2 rounded-[var(--radius-md)] border border-panel-border p-3">
        <legend className="px-1 text-[13px] font-medium">
          Handoff: end the call politely and flag it for a team follow-up
        </legend>
        <Checkbox
          label="When the caller asks for a person"
          checked={h.on_request_for_human}
          disabled={ro}
          onChange={(e) => set("handoff", { ...h, on_request_for_human: e.target.checked })}
        />
        <Checkbox
          label="After repeated misunderstandings"
          checked={h.on_repeated_misunderstanding}
          disabled={ro}
          onChange={(e) => set("handoff", { ...h, on_repeated_misunderstanding: e.target.checked })}
        />
        <Checkbox
          label="When a prohibited topic comes up"
          checked={h.on_prohibited_topic}
          disabled={ro}
          onChange={(e) => set("handoff", { ...h, on_prohibited_topic: e.target.checked })}
        />
        <Area
          label="Handoff message"
          value={h.message}
          onChange={(v) => set("handoff", { ...h, message: v })}
          ro={ro}
          max={300}
          rows={2}
        />
        {handoffNote ? <p className="text-xs text-panel-muted">{handoffNote}</p> : null}
      </fieldset>
    </div>
  );
}

// ------------------------------------------------------------------ side panels

function ValidationPanel({
  report,
  current,
}: {
  report: ValidationReport | null;
  current: boolean;
}) {
  return (
    <Panel title="Validation" icon={<ShieldCheck size={16} />}>
      {!report ? (
        <EmptyState
          compact
          title="Not validated yet"
          description="Validate to see what blocks publishing."
        />
      ) : (
        <div className="flex flex-col gap-2">
          <p className="flex items-center gap-2 text-sm">
            {report.status === "passed" ? (
              <CheckCircle2 size={16} className="text-success-ink" aria-hidden="true" />
            ) : (
              <CircleAlert
                size={16}
                className={report.status === "blocked" ? "text-danger-ink" : "text-warning-ink"}
                aria-hidden="true"
              />
            )}
            <span className="font-medium capitalize">{report.status}</span>
            {!current ? <Badge tone="warning">Draft changed since</Badge> : null}
          </p>
          <ul className="flex flex-col gap-1.5" aria-label="Validation checks">
            {report.checks.map((c) => (
              <li key={c.id} className="flex items-start gap-2 text-sm">
                <Badge
                  tone={
                    c.severity === "blocked"
                      ? "danger"
                      : c.severity === "warning"
                        ? "warning"
                        : "neutral"
                  }
                >
                  {c.severity}
                </Badge>
                <span>
                  <span className="text-xs text-panel-muted">{c.section} · </span>
                  {c.message}
                </span>
              </li>
            ))}
          </ul>
          <p className="text-xs text-panel-muted">
            Conflict detection is partial: review instructions yourself before publishing.
          </p>
        </div>
      )}
    </Panel>
  );
}

function PreviewPanel({ agentId, disabledReason }: { agentId: string; disabledReason?: string }) {
  const { agents } = useAgents();
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<AgentPreview | null>(null);
  const [showPrompt, setShowPrompt] = useState(false);
  async function run(e: FormEvent) {
    e.preventDefault();
    if (!agents || !message.trim()) return;
    setBusy(true);
    setError(null);
    try {
      setResult(await agents.preview(agentId, message.trim(), []));
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Panel title="Preview (not a call)" icon={<MessageSquare size={16} />}>
      <form className="flex flex-col gap-2" onSubmit={run}>
        <Input
          label="Sample caller message"
          value={message}
          onChange={(e) => setMessage(e.target.value)}
          maxLength={500}
        />
        <Button
          type="submit"
          size="sm"
          loading={busy}
          disabledReason={disabledReason ?? (message.trim() ? undefined : "Type a sample message.")}
        >
          Preview reply
        </Button>
      </form>
      {error ? <FormAlert tone="error">{error}</FormAlert> : null}
      {result ? (
        <div className="mt-3 flex flex-col gap-2 text-sm" aria-live="polite">
          {result.reply ? (
            <div className="rounded-[var(--radius-md)] border border-panel-border p-2.5">
              <p className="text-xs text-panel-muted">Generated preview</p>
              <p>{result.reply}</p>
            </div>
          ) : null}
          {result.note ? <p className="text-xs text-panel-muted">{result.note}</p> : null}
          <p className="text-xs text-panel-muted">
            Knowledge passages:{" "}
            {result.evidence.length
              ? result.evidence
                  .map((e) => `${e.title}${e.anchor ? ` (${e.anchor})` : ""}`)
                  .join(", ")
              : "none"}{" "}
            · Tools: none · Side effects: {result.side_effects}
          </p>
          <Checkbox
            label="Show the assembled system prompt"
            checked={showPrompt}
            onChange={(e) => setShowPrompt(e.target.checked)}
          />
          {showPrompt ? (
            <pre
              tabIndex={0}
              aria-label="Assembled system prompt"
              className="max-h-96 overflow-auto whitespace-pre-wrap rounded-[var(--radius-sm)] bg-panel-sunken p-2.5 text-xs"
            >
              {result.system_prompt}
            </pre>
          ) : null}
        </div>
      ) : null}
    </Panel>
  );
}

function VersionsPanel({
  agentId,
  canPublish,
  tick,
  onRolledBack,
}: {
  agentId: string;
  canPublish: boolean;
  tick: number;
  onRolledBack: () => void;
}) {
  const { tid, agents } = useAgents();
  const list = useResource(
    tid ? `${tid}:agent-versions:${agentId}:${tick}` : null,
    useCallback((s: AbortSignal) => agents!.versions(agentId, { signal: s }), [agents, agentId]),
  );
  const [diff, setDiff] = useState<{ v: number; d: AgentDiff } | null>(null);
  const [error, setError] = useState<string | null>(null);
  return (
    <Panel title="Versions" icon={<History size={16} />}>
      {!list.data ? (
        <Skeleton className="h-24" />
      ) : list.data.length === 0 ? (
        <EmptyState
          compact
          title="Not published yet"
          description="Publishing creates an immutable version that calls use."
        />
      ) : (
        <ol className="flex flex-col gap-2" aria-label="Versions">
          {list.data.map((v) => (
            <li key={v.id} className="flex flex-wrap items-center justify-between gap-2 text-sm">
              <span className="flex items-center gap-2">
                <span className="font-medium">v{v.version_number}</span>
                {v.current ? <Badge tone="success">Live</Badge> : null}
                <span className="text-xs text-panel-muted">
                  {relativeTime(v.published_at)} · {v.change_count} change
                  {v.change_count === 1 ? "" : "s"}
                  {v.source_version_id ? " · rollback" : ""}
                </span>
              </span>
              <span className="flex gap-1">
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={async () =>
                    setDiff({ v: v.version_number, d: await agents!.diff(agentId, v.id, null) })
                  }
                >
                  Diff vs draft
                </Button>
                {!v.current ? (
                  <Button
                    size="sm"
                    variant="ghost"
                    leadingIcon={<Undo2 size={13} />}
                    disabledReason={canPublish ? undefined : "Needs the agents publish permission."}
                    onClick={async () => {
                      setError(null);
                      try {
                        await agents!.rollback(agentId, v.id);
                        list.reload();
                        onRolledBack();
                      } catch (err) {
                        setError(describeError(err));
                      }
                    }}
                  >
                    Roll back
                  </Button>
                ) : null}
              </span>
            </li>
          ))}
        </ol>
      )}
      {error ? <FormAlert tone="error">{error}</FormAlert> : null}
      {diff ? (
        <div className="mt-3 text-xs">
          <p className="font-medium">
            v{diff.v} → current draft: {diff.d.count} difference{diff.d.count === 1 ? "" : "s"}
          </p>
          <ul className="mt-1 flex flex-col gap-1" aria-label="Differences">
            {diff.d.changed.slice(0, 30).map((c) => (
              <li key={c.field} className="break-all font-mono">
                {c.field}: {JSON.stringify(c.from)} → {JSON.stringify(c.to)}
              </li>
            ))}
            {diff.d.added.slice(0, 10).map((f) => (
              <li key={`+${f}`} className="break-all font-mono">
                + {f}
              </li>
            ))}
            {diff.d.removed.slice(0, 10).map((f) => (
              <li key={`-${f}`} className="break-all font-mono">
                − {f}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </Panel>
  );
}

function PublishDialog({
  open,
  onClose,
  d,
  onPublished,
}: {
  open: boolean;
  onClose: () => void;
  d: AgentDetail;
  onPublished: () => void;
}) {
  const { agents } = useAgents();
  const [ack, setAck] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const warnings = d.validation_report?.checks.filter((c) => c.severity === "warning") ?? [];
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={`Publish ${d.name}?`}
      description="Creates a new immutable version. New calls use it; calls already started keep their version."
    >
      <div className="flex flex-col gap-3">
        {warnings.length ? (
          <>
            <ul className="list-disc pl-5 text-sm">
              {warnings.map((w) => (
                <li key={w.id}>{w.message}</li>
              ))}
            </ul>
            <Checkbox
              label="I reviewed these warnings"
              checked={ack}
              onChange={(e) => setAck(e.target.checked)}
            />
          </>
        ) : null}
        {error ? <FormAlert tone="error">{error}</FormAlert> : null}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button
            leadingIcon={<Rocket size={14} />}
            loading={busy}
            disabledReason={warnings.length && !ack ? "Acknowledge the warnings first." : undefined}
            onClick={async () => {
              setBusy(true);
              setError(null);
              try {
                await agents!.publish(d.id, d.draft_revision, ack);
                onPublished();
              } catch (err) {
                setError(describeError(err));
              } finally {
                setBusy(false);
              }
            }}
          >
            Publish
          </Button>
        </div>
      </div>
    </Dialog>
  );
}

function Lifecycle({
  d,
  readOnly,
  onChanged,
  onDeleted,
}: {
  d: AgentDetail;
  readOnly: boolean;
  onChanged: () => void;
  onDeleted: () => void;
}) {
  const router = useRouter();
  const { agents } = useAgents();
  const [error, setError] = useState<string | null>(null);
  const reason = readOnly
    ? "Needs the agents manage permission."
    : d.status === "archived"
      ? "Archived agents are read-only."
      : undefined;
  async function act(fn: () => Promise<unknown>, after = onChanged) {
    setError(null);
    try {
      await fn();
      after();
    } catch (err) {
      setError(describeError(err));
    }
  }
  return (
    <Panel title="Lifecycle" icon={<Power size={16} />}>
      <div className="flex flex-wrap gap-2">
        {d.status === "disabled" ? (
          <Button
            size="sm"
            variant="secondary"
            disabledReason={reason}
            onClick={() => act(() => agents!.enable(d.id))}
          >
            Enable
          </Button>
        ) : (
          <Button
            size="sm"
            variant="secondary"
            disabledReason={
              reason ?? (d.published_version_id ? undefined : "Nothing published to disable.")
            }
            onClick={() => act(() => agents!.disable(d.id))}
          >
            Disable new calls
          </Button>
        )}
        <Button
          size="sm"
          variant="secondary"
          leadingIcon={<Copy size={14} />}
          disabledReason={readOnly ? "Needs the agents manage permission." : undefined}
          onClick={() =>
            act(
              async () => {
                const c = await agents!.duplicate(d.id, `${d.name} copy`.slice(0, 80));
                router.push(`/agents/${c.id}`);
              },
              () => undefined,
            )
          }
        >
          Duplicate
        </Button>
        <Button
          size="sm"
          variant="secondary"
          disabledReason={reason}
          onClick={() => act(() => agents!.archive(d.id))}
        >
          Archive
        </Button>
        <Button
          size="sm"
          variant="danger"
          leadingIcon={<Trash2 size={14} />}
          disabledReason={
            reason ??
            (d.published_version_id
              ? "Published agents are kept for call history: archive instead."
              : undefined)
          }
          onClick={() => act(() => agents!.remove(d.id), onDeleted)}
        >
          Delete draft agent
        </Button>
      </div>
      <p className="mt-2 text-xs text-panel-muted">
        Disabling stops new calls immediately; calls already in progress finish on their pinned
        version.
      </p>
      {error ? <FormAlert tone="error">{error}</FormAlert> : null}
    </Panel>
  );
}
