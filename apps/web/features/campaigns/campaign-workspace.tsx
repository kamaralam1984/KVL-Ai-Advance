"use client";

/* eslint-disable @typescript-eslint/no-explicit-any -- the campaign configuration is a server-validated JSON document */
import {
  Ban,
  CalendarClock,
  CheckCircle2,
  CircleAlert,
  Copy,
  Download,
  LayoutTemplate,
  Pause,
  PhoneOutgoing,
  Play,
  Save,
  Send,
  ShieldCheck,
  Upload,
  Users,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useState } from "react";

import { Device, Readout } from "@/components/device/device";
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
  TableShell,
  Tabs,
} from "@/components/ui";
import { useAgents } from "@/features/agents/use-agents";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import { useResource } from "@/features/crm/use-resource";
import { relativeTime } from "@/features/dashboard/format";
import { download } from "@/features/testing-lab/use-testing";
import { ApiError } from "@/lib/api/client";
import type { CampaignDetail } from "@/lib/api/contracts";

import { CSTATUS_TONE, TYPE_LABEL, useCampaigns } from "./campaigns-home";

const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"] as const;
const DISPOSITIONS = [
  "connected",
  "no_answer",
  "busy",
  "failed",
  "callback_requested",
  "not_interested",
  "qualified",
  "unqualified",
  "wrong_number",
  "other",
];
const NEVER_RETRY = ["not_interested", "wrong_number", "qualified", "connected"];
const LEAD_STATUSES = [
  "new",
  "contacted",
  "interested",
  "follow_up",
  "qualified",
  "appointment_pending",
  "converted",
  "not_interested",
];
const ACTION_LABEL: Record<string, string> = {
  submit: "Submit for approval",
  approve: "Approve",
  reject: "Reject",
  schedule: "Schedule",
  pause: "Pause",
  resume: "Resume",
  cancel: "Cancel campaign",
  archive: "Archive",
};
const ACTION_PATH: Record<string, string> = { submit: "submit-approval" };

export function CampaignWorkspace({ campaignId }: { campaignId: string }) {
  const { tid, cs, can } = useCampaigns();
  const [tick, setTick] = useState(0);
  const [tab, setTab] = useState("basics"); // survives the per-revision remount of the editor
  const res = useResource(
    tid ? `${tid}:campaign:${campaignId}:${tick}` : null,
    useCallback((s: AbortSignal) => cs!.get(campaignId, { signal: s }), [cs, campaignId]),
  );
  if (!can.view) return <EmptyState title="Campaigns aren't available for your role" />;
  if (res.error && !res.data)
    return (
      <ErrorState
        title="Couldn’t load this campaign"
        description={res.error}
        onRetry={res.reload}
      />
    );
  if (!res.data) return <Skeleton className="h-96" />;
  return (
    <Editor
      key={`${res.data.id}:${res.data.revision}:${res.data.status}`}
      d={res.data}
      tab={tab}
      setTab={setTab}
      onChanged={() => setTick((x) => x + 1)}
    />
  );
}

function Editor({
  d,
  tab,
  setTab,
  onChanged,
}: {
  d: CampaignDetail;
  tab: string;
  setTab: (t: string) => void;
  onChanged: () => void;
}) {
  const { cs, can } = useCampaigns();
  const router = useRouter();
  const [basics, setBasics] = useState({
    name: d.name,
    campaign_type: d.campaign_type,
    objective: d.objective,
    description: d.description ?? "",
    tags: d.tags.join(", "),
  });
  const [cfg, setCfg] = useState<any>(d.configuration);
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<null | { message: string; run: () => Promise<unknown> }>(
    null,
  );
  const readOnly = !can.manage || !d.editable;
  const setC = (path: string, value: unknown) => {
    setCfg((c: any) => {
      const next = structuredClone(c);
      const keys = path.split(".");
      let o = next;
      for (const k of keys.slice(0, -1)) o = o[k];
      o[keys[keys.length - 1]!] = value;
      return next;
    });
    setDirty(true);
  };
  async function run(label: string, fn: () => Promise<unknown>) {
    setBusy(label);
    setError(null);
    try {
      await fn();
      setDirty(false);
      onChanged();
    } catch (err) {
      if (err instanceof ApiError && err.code === "campaign_change_needs_confirmation") {
        setConfirm({ message: err.message, run: fn });
      } else setError(describeError(err));
    } finally {
      setBusy(null);
    }
  }
  const save = (confirmInvalidate = false) =>
    cs!.update(d.id, {
      revision: d.revision,
      confirm_invalidate: confirmInvalidate,
      name: basics.name.trim(),
      campaign_type: basics.campaign_type,
      objective: basics.objective,
      description: basics.description,
      tags: basics.tags
        .split(",")
        .map((t) => t.trim())
        .filter(Boolean),
      configuration: cfg,
    });
  const v = d.last_validation;
  const tabs = [
    {
      id: "basics",
      label: "1 · Basics & goals",
      content: (
        <Basics
          basics={basics}
          setBasics={(b) => {
            setBasics(b);
            setDirty(true);
          }}
          cfg={cfg}
          setC={setC}
          ro={readOnly}
        />
      ),
    },
    {
      id: "agent",
      label: "2 · Agent",
      content: <AgentTab cfg={cfg} setC={setC} ro={readOnly} d={d} />,
    },
    {
      id: "audience",
      label: "3 · Audience",
      content: (
        <AudienceTab
          d={d}
          cfg={cfg}
          setC={setC}
          ro={readOnly}
          dirty={dirty}
          onSnapshot={(file) =>
            run("aud", async () => {
              if (dirty) await save(true);
              const fresh = await cs!.get(d.id);
              if (file) await cs!.importAudience(fresh.id, file, true);
              else await cs!.snapshot(fresh.id, true);
            })
          }
        />
      ),
    },
    {
      id: "schedule",
      label: "4 · Schedule",
      content: <ScheduleTab d={d} cfg={cfg} setC={setC} ro={readOnly} />,
    },
    {
      id: "attempts",
      label: "5 · Attempts & rules",
      content: <AttemptsTab cfg={cfg} setC={setC} ro={readOnly} />,
    },
    {
      id: "review",
      label: "6 · Review & approval",
      content: <ReviewTab d={d} dirty={dirty} busy={busy} run={run} />,
    },
    {
      id: "monitor",
      label: "7 · Monitor",
      content: (
        <MonitorTab d={d} run={run} onDuplicated={(id) => router.push(`/campaigns/${id}`)} />
      ),
    },
  ];
  return (
    <div className="flex flex-col gap-4">
      <Panel
        title={d.name}
        icon={<Users size={16} />}
        actions={
          <span className="flex flex-wrap items-center gap-2">
            <Badge>{TYPE_LABEL[d.campaign_type] ?? d.campaign_type}</Badge>
            <Badge tone={CSTATUS_TONE[d.status] ?? "neutral"}>{d.status.replace(/_/g, " ")}</Badge>
          </span>
        }
      >
        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            leadingIcon={<Save size={14} />}
            loading={busy === "save"}
            disabledReason={
              readOnly
                ? d.editable
                  ? "Needs the campaigns manage permission."
                  : `A ${d.status} campaign cannot be edited.`
                : dirty
                  ? undefined
                  : "No unsaved changes."
            }
            onClick={() => run("save", () => save(false))}
          >
            Save changes
          </Button>
          <Button
            size="sm"
            variant="secondary"
            leadingIcon={<ShieldCheck size={14} />}
            loading={busy === "validate"}
            disabledReason={
              !can.manage
                ? "Needs the campaigns manage permission."
                : dirty
                  ? "Save first."
                  : ["draft", "needs_changes", "ready"].includes(d.status)
                    ? undefined
                    : `A ${d.status.replace(/_/g, " ")} campaign is not re-validated.`
            }
            onClick={() => run("validate", () => cs!.validate(d.id))}
          >
            Validate
          </Button>
          {dirty ? <span className="text-xs text-warning-ink">Unsaved changes</span> : null}
          <span className="text-xs text-panel-muted">
            Revision {d.revision}
            {d.current_version
              ? ` · version ${d.current_version.version_number}${d.current_version.matches_configuration ? "" : " (outdated)"}`
              : ""}
            {v ? ` · validation ${v.status}` : ""}
            {d.approved_version_id ? " · approved snapshot" : ""}
          </span>
        </div>
        {error ? (
          <div className="mt-2">
            <FormAlert tone="error">{error}</FormAlert>
          </div>
        ) : null}
        <p className="mt-2 text-xs text-panel-muted">{d.execution.reason}</p>
      </Panel>
      <Panel title="Configuration">
        <Tabs label="Campaign steps" value={tab} onValueChange={setTab} items={tabs} />
      </Panel>
      <Dialog
        open={confirm !== null}
        onClose={() => setConfirm(null)}
        title="Withdraw approval?"
        description={confirm?.message}
      >
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setConfirm(null)}>
            Keep as is
          </Button>
          <Button
            variant="danger"
            onClick={() => {
              const c = confirm;
              setConfirm(null);
              if (c) void run("save", () => save(true));
            }}
          >
            Change and withdraw approval
          </Button>
        </div>
      </Dialog>
    </div>
  );
}

type TabP = { cfg: any; setC: (path: string, v: unknown) => void; ro: boolean };

function Basics({
  basics,
  setBasics,
  cfg,
  setC,
  ro,
}: TabP & {
  basics: {
    name: string;
    campaign_type: string;
    objective: string;
    description: string;
    tags: string;
  };
  setBasics: (b: any) => void;
}) {
  const g = cfg.goals;
  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        <Input
          label="Campaign name"
          value={basics.name}
          disabled={ro}
          maxLength={120}
          onChange={(e) => setBasics({ ...basics, name: e.target.value })}
        />
        <Select
          label="Type"
          value={basics.campaign_type}
          disabled={ro}
          onChange={(e) => setBasics({ ...basics, campaign_type: e.target.value })}
          options={Object.entries(TYPE_LABEL).map(([v, l]) => ({ value: v, label: l }))}
        />
        <Input
          label="Objective"
          value={basics.objective}
          disabled={ro}
          maxLength={500}
          onChange={(e) => setBasics({ ...basics, objective: e.target.value })}
        />
        <Input
          label="Tags (comma separated)"
          value={basics.tags}
          disabled={ro}
          onChange={(e) => setBasics({ ...basics, tags: e.target.value })}
        />
        <Input
          label="Description / internal notes"
          value={basics.description}
          disabled={ro}
          maxLength={1000}
          onChange={(e) => setBasics({ ...basics, description: e.target.value })}
        />
      </div>
      <h3 className="text-sm font-semibold">Goal & outcomes</h3>
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        <Input
          label="Primary goal"
          value={g.primary}
          disabled={ro}
          maxLength={300}
          onChange={(e) => setC("goals.primary", e.target.value)}
        />
        <Input
          label="Success definition"
          value={g.success_definition}
          disabled={ro}
          maxLength={500}
          onChange={(e) => setC("goals.success_definition", e.target.value)}
        />
        <Input
          label="Required captured fields (agent field keys, comma separated)"
          value={g.required_fields.join(", ")}
          disabled={ro}
          onChange={(e) =>
            setC(
              "goals.required_fields",
              e.target.value
                .split(",")
                .map((x) => x.trim())
                .filter(Boolean),
            )
          }
        />
        <Input
          label="Completion condition"
          value={g.completion}
          disabled={ro}
          maxLength={300}
          onChange={(e) => setC("goals.completion", e.target.value)}
        />
      </div>
      <ol className="flex flex-col gap-2" aria-label="Outcome categories">
        {g.outcomes.map((o: any, i: number) => (
          <li
            key={i}
            className="grid grid-cols-1 items-end gap-2 sm:grid-cols-[10rem_1fr_auto_auto]"
          >
            <Input
              label={`Outcome ${i + 1} key`}
              value={o.key}
              disabled={ro}
              onChange={(e) =>
                setC(
                  "goals.outcomes",
                  g.outcomes.map((x: any, j: number) =>
                    j === i ? { ...x, key: e.target.value } : x,
                  ),
                )
              }
            />
            <Input
              label="Label"
              value={o.label}
              disabled={ro}
              onChange={(e) =>
                setC(
                  "goals.outcomes",
                  g.outcomes.map((x: any, j: number) =>
                    j === i ? { ...x, label: e.target.value } : x,
                  ),
                )
              }
            />
            <Checkbox
              label="Success"
              checked={o.success}
              disabled={ro}
              onChange={(e) =>
                setC(
                  "goals.outcomes",
                  g.outcomes.map((x: any, j: number) =>
                    j === i ? { ...x, success: e.target.checked } : x,
                  ),
                )
              }
            />
            <Button
              size="sm"
              variant="ghost"
              aria-label={`Remove outcome ${i + 1}`}
              disabledReason={ro ? "Read-only." : undefined}
              onClick={() =>
                setC(
                  "goals.outcomes",
                  g.outcomes.filter((_: any, j: number) => j !== i),
                )
              }
            >
              Remove
            </Button>
          </li>
        ))}
      </ol>
      <div>
        <Button
          size="sm"
          variant="secondary"
          disabledReason={ro ? "Read-only." : undefined}
          onClick={() =>
            setC("goals.outcomes", [
              ...g.outcomes,
              { key: `outcome_${g.outcomes.length + 1}`, label: "", success: false },
            ])
          }
        >
          Add outcome
        </Button>
      </div>
    </div>
  );
}

function AgentTab({ cfg, setC, ro, d }: TabP & { d: CampaignDetail }) {
  const { tid, agents, can } = useAgents();
  const list = useResource(
    tid && can.view ? `${tid}:agents:published` : null,
    useCallback((s: AbortSignal) => agents!.list(null, { signal: s }), [agents]),
  );
  const agentId: string = cfg.agent.agent_id ?? "";
  const versions = useResource(
    tid && agentId ? `${tid}:agent-versions:${agentId}` : null,
    useCallback((s: AbortSignal) => agents!.versions(agentId, { signal: s }), [agents, agentId]),
  );
  const binding = (d.last_validation as any)?.binding ?? {};
  if (!can.view)
    return (
      <p className="text-sm text-panel-muted">
        You can’t view agents, so the agent cannot be chosen here.
      </p>
    );
  return (
    <div className="flex flex-col gap-3">
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        <Select
          label="Agent"
          value={agentId}
          disabled={ro}
          onChange={(e) => {
            setC("agent", { agent_id: e.target.value || null, version_id: null });
          }}
          options={[
            {
              value: "",
              label:
                d.campaign_type === "human_assisted" ? "None (human-assisted)" : "Choose an agent…",
            },
            ...(list.data ?? [])
              .filter((a) => a.published_version_id)
              .map((a) => ({ value: a.id, label: `${a.name} (${a.status})` })),
          ]}
        />
        <Select
          label="Immutable version"
          value={cfg.agent.version_id ?? ""}
          disabled={ro || !agentId}
          onChange={(e) => setC("agent.version_id", e.target.value || null)}
          options={[
            { value: "", label: "Choose a version…" },
            ...(versions.data ?? []).map((v) => ({
              value: v.id,
              label: `v${v.version_number}${v.current ? " · live" : ""}`,
            })),
          ]}
        />
      </div>
      <p className="text-xs text-panel-muted">
        The campaign stays pinned to this version. Agent versions are never swapped silently after
        approval.
      </p>
      {binding.agent_name ? (
        <Device
          title="Agent readiness"
          subtitle={`From the last validation · ${binding.agent_name} v${binding.version_number}`}
        >
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            <Readout
              label="Voice"
              value={
                binding.voice ? `${binding.voice.profile} v${binding.voice.version_number}` : null
              }
            />
            <Readout
              label="Knowledge"
              value={
                binding.knowledge
                  ? `${binding.knowledge.collections - binding.knowledge.unavailable}/${binding.knowledge.collections}`
                  : null
              }
            />
            <Readout
              label="Tests passed"
              value={binding.test_evidence ? String(binding.test_evidence.passed) : null}
            />
            <Readout
              label="Critical fails"
              value={binding.test_evidence ? String(binding.test_evidence.critical_failures) : null}
              tone={binding.test_evidence?.critical_failures ? "bad" : undefined}
            />
          </div>
        </Device>
      ) : null}
    </div>
  );
}

function AudienceTab({
  d,
  cfg,
  setC,
  ro,
  dirty,
  onSnapshot,
}: TabP & { d: CampaignDetail; dirty: boolean; onSnapshot: (file: File | null) => void }) {
  const { tid, cs, can } = useCampaigns();
  const [elig, setElig] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const page = useResource(
    tid && d.audience ? `${tid}:campaign-aud:${d.id}:${d.audience.snapshot_id}:${elig}` : null,
    useCallback(
      (s: AbortSignal) => cs!.audience(d.id, elig || null, 0, { signal: s }),
      [cs, d.id, elig],
    ),
  );
  const src = cfg.audience;
  const s = (d.audience?.summary ?? {}) as Record<string, any>;
  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
        <Select
          label="Source"
          value={src.type === "lead_ids" ? "crm_filter" : src.type}
          disabled={ro}
          onChange={(e) => setC("audience.type", e.target.value)}
          options={[
            { value: "none", label: "Choose…" },
            { value: "crm_filter", label: "CRM leads by filter" },
            { value: "import", label: "Upload CSV/XLSX (matched to CRM)" },
          ]}
        />
        {src.type === "crm_filter" ? (
          <>
            <Select
              label="Lead priority"
              value={src.filters.priority ?? ""}
              disabled={ro}
              onChange={(e) => setC("audience.filters.priority", e.target.value || null)}
              options={[
                { value: "", label: "Any" },
                { value: "high", label: "High" },
                { value: "normal", label: "Normal" },
                { value: "low", label: "Low" },
              ]}
            />
            <Input
              label="Preferred language (e.g. hi, en)"
              value={src.filters.language ?? ""}
              disabled={ro}
              maxLength={16}
              onChange={(e) => setC("audience.filters.language", e.target.value || null)}
            />
          </>
        ) : null}
      </div>
      {src.type === "crm_filter" ? (
        <fieldset className="flex flex-wrap gap-3">
          <legend className="mb-1 text-sm font-medium">Lead status (none = any)</legend>
          {LEAD_STATUSES.map((st) => (
            <Checkbox
              key={st}
              label={st.replace(/_/g, " ")}
              checked={src.filters.status.includes(st)}
              disabled={ro}
              onChange={(e) =>
                setC(
                  "audience.filters.status",
                  e.target.checked
                    ? [...src.filters.status, st]
                    : src.filters.status.filter((x: string) => x !== st),
                )
              }
            />
          ))}
        </fieldset>
      ) : null}
      {src.type === "import" || src.type === "none" ? (
        <label className="flex flex-col gap-1 text-sm">
          <span className="font-medium">Audience file (.csv/.xlsx with a “phone” column)</span>
          <input
            type="file"
            accept=".csv,.xlsx"
            disabled={ro}
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            className="text-sm"
          />
          <span className="text-xs text-panel-muted">
            Numbers are matched to existing CRM leads. People not in the CRM are excluded: add them
            through CRM import first, so consent stays recorded there.
          </span>
        </label>
      ) : null}
      <div className="flex flex-wrap gap-2">
        <Button
          leadingIcon={file ? <Upload size={14} /> : <Users size={14} />}
          disabledReason={
            ro
              ? "Read-only."
              : !file && src.type !== "crm_filter"
                ? "Choose filters or a file."
                : undefined
          }
          onClick={() => onSnapshot(file)}
        >
          {file
            ? "Import & snapshot"
            : d.audience
              ? "Refresh snapshot (new version)"
              : "Create snapshot"}
        </Button>
        {d.audience ? (
          <Button
            variant="ghost"
            leadingIcon={<Download size={14} />}
            disabledReason={can.export ? undefined : "Needs the campaigns export permission."}
            onClick={async () => download(await cs!.audienceReport(d.id), "campaign-audience.csv")}
          >
            Validation report (CSV)
          </Button>
        ) : null}
        {dirty ? (
          <span className="self-center text-xs text-panel-muted">
            Unsaved changes are saved first.
          </span>
        ) : null}
      </div>
      {d.audience ? (
        <>
          <Device
            title={`Audience snapshot v${d.audience.version_number}`}
            subtitle={`Taken ${relativeTime(d.audience.created_at)} · immutable`}
          >
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-7">
              <Readout label="Total" value={String(s.total ?? 0)} />
              <Readout label="Eligible" value={String(s.eligible ?? 0)} tone="ok" />
              <Readout
                label="Excluded"
                value={String(s.excluded ?? 0)}
                tone={s.excluded ? "warn" : undefined}
              />
              <Readout
                label="Review"
                value={String(s.review ?? 0)}
                tone={s.review ? "warn" : undefined}
              />
              <Readout label="Duplicates" value={String(s.duplicates ?? 0)} />
              <Readout label="Suppressed" value={String(s.suppressed ?? 0)} />
              <Readout label="No consent" value={String(s.consent_unknown ?? 0)} />
            </div>
          </Device>
          <div className="sm:max-w-xs">
            <Select
              label="Show"
              value={elig}
              onChange={(e) => setElig(e.target.value)}
              options={[
                { value: "", label: "Everyone" },
                { value: "eligible", label: "Eligible" },
                { value: "excluded", label: "Excluded" },
                { value: "review", label: "Needs review" },
              ]}
            />
          </div>
          {page.data ? (
            <TableShell
              caption="Audience records"
              columns={[
                { key: "p", header: "#", width: "w-[3rem]" },
                { key: "n", header: "Contact" },
                { key: "tz", header: "Time zone", className: "hidden md:table-cell" },
                { key: "e", header: "Eligibility", width: "w-[7rem]" },
                { key: "r", header: "Reasons", className: "hidden sm:table-cell" },
              ]}
              isEmpty={page.data.items.length === 0}
              empty={<EmptyState compact title="Nobody here" />}
            >
              {page.data.items.map((r) => (
                <tr key={r.position} className="border-b border-panel-border text-sm last:border-0">
                  <td className="px-2 py-1.5 tabular">{r.position}</td>
                  <td className="px-2 py-1.5">
                    {r.first_name ?? "—"}
                    <p className="text-xs text-panel-muted">{r.phone ?? "no number"}</p>
                  </td>
                  <td className="hidden px-2 py-1.5 text-xs md:table-cell">
                    {r.timezone ?? "unknown"}
                  </td>
                  <td className="px-2 py-1.5">
                    <Badge
                      tone={
                        r.eligibility === "eligible"
                          ? "success"
                          : r.eligibility === "review"
                            ? "warning"
                            : "danger"
                      }
                    >
                      {r.eligibility}
                    </Badge>
                  </td>
                  <td className="hidden px-2 py-1.5 text-xs sm:table-cell">
                    {r.reasons.map((x) => x.text).join("; ") || "—"}
                  </td>
                </tr>
              ))}
            </TableShell>
          ) : (
            <Skeleton className="h-24" />
          )}
        </>
      ) : (
        <p className="text-sm text-panel-muted">
          No snapshot yet. Choose a source and create one: eligibility is checked on the server.
        </p>
      )}
    </div>
  );
}

function ScheduleTab({ d, cfg, setC, ro }: TabP & { d: CampaignDetail }) {
  const { tid, cs } = useCampaigns();
  const s = cfg.schedule;
  const prev = useResource(
    tid ? `${tid}:campaign-sched:${d.id}:${d.revision}` : null,
    useCallback((sig: AbortSignal) => cs!.schedulePreview(d.id, { signal: sig }), [cs, d.id]),
  );
  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
        <Input
          label="Start date"
          type="date"
          value={s.start_date ?? ""}
          disabled={ro}
          onChange={(e) => setC("schedule.start_date", e.target.value || null)}
        />
        <Input
          label="End date (optional)"
          type="date"
          value={s.end_date ?? ""}
          disabled={ro}
          onChange={(e) => setC("schedule.end_date", e.target.value || null)}
        />
        <Input
          label="Campaign time zone (IANA)"
          value={s.timezone}
          disabled={ro}
          maxLength={64}
          onChange={(e) => setC("schedule.timezone", e.target.value)}
        />
        <Select
          label="Contact windows apply in"
          value={s.tz_strategy}
          disabled={ro}
          onChange={(e) => setC("schedule.tz_strategy", e.target.value)}
          options={[
            { value: "contact_local", label: "Each contact’s local time" },
            { value: "campaign", label: "Campaign time zone" },
          ]}
        />
      </div>
      <fieldset className="flex flex-wrap gap-3">
        <legend className="mb-1 text-sm font-medium">Allowed days</legend>
        {DAYS.map((day) => (
          <Checkbox
            key={day}
            label={day}
            checked={s.days.includes(day)}
            disabled={ro}
            onChange={(e) =>
              setC(
                "schedule.days",
                e.target.checked ? [...s.days, day] : s.days.filter((x: string) => x !== day),
              )
            }
          />
        ))}
      </fieldset>
      <ol className="flex flex-col gap-2" aria-label="Contact windows">
        {s.windows.map((w: any, i: number) => (
          <li key={i} className="grid grid-cols-2 items-end gap-2 sm:grid-cols-[8rem_8rem_auto]">
            <Input
              label={`Window ${i + 1} from`}
              type="time"
              value={w.start}
              disabled={ro}
              onChange={(e) =>
                setC(
                  "schedule.windows",
                  s.windows.map((x: any, j: number) =>
                    j === i ? { ...x, start: e.target.value } : x,
                  ),
                )
              }
            />
            <Input
              label="to"
              type="time"
              value={w.end}
              disabled={ro}
              onChange={(e) =>
                setC(
                  "schedule.windows",
                  s.windows.map((x: any, j: number) =>
                    j === i ? { ...x, end: e.target.value } : x,
                  ),
                )
              }
            />
            <Button
              size="sm"
              variant="ghost"
              aria-label={`Remove window ${i + 1}`}
              disabledReason={ro ? "Read-only." : undefined}
              onClick={() =>
                setC(
                  "schedule.windows",
                  s.windows.filter((_: any, j: number) => j !== i),
                )
              }
            >
              Remove
            </Button>
          </li>
        ))}
      </ol>
      <div className="flex flex-wrap items-end gap-2">
        <Button
          size="sm"
          variant="secondary"
          disabledReason={
            ro ? "Read-only." : s.windows.length >= 4 ? "At most 4 windows." : undefined
          }
          onClick={() => setC("schedule.windows", [...s.windows, { start: "10:00", end: "13:00" }])}
        >
          Add window
        </Button>
        <div className="min-w-[16rem] flex-1">
          <Input
            label="Blackout dates (YYYY-MM-DD, comma separated)"
            value={s.blackout_dates.join(", ")}
            disabled={ro}
            onChange={(e) =>
              setC(
                "schedule.blackout_dates",
                e.target.value
                  .split(",")
                  .map((x) => x.trim())
                  .filter((x) => /^\d{4}-\d{2}-\d{2}$/.test(x)),
              )
            }
          />
        </div>
      </div>
      <Panel title="Schedule preview" icon={<CalendarClock size={16} />}>
        {!prev.data ? (
          prev.error ? (
            <p className="text-sm text-danger-ink">{prev.error}</p>
          ) : (
            <Skeleton className="h-20" />
          )
        ) : (
          <div className="flex flex-col gap-3 text-sm">
            <p className="text-xs text-panel-muted">Saved configuration · {prev.data.note}</p>
            <ul className="flex flex-wrap gap-1.5" aria-label="Calendar">
              {prev.data.calendar.map((c) => (
                <li key={c.date}>
                  <Badge tone={c.allowed ? "success" : "neutral"}>
                    {c.date.slice(5)} {c.weekday}
                  </Badge>
                </li>
              ))}
            </ul>
            {prev.data.buckets.length ? (
              <ul className="flex flex-col gap-1">
                {prev.data.buckets.map((b) => (
                  <li key={b.timezone}>
                    {b.timezone}: {b.eligible} eligible ·{" "}
                    {b.windows
                      .map(
                        (w) =>
                          `${w.local} local = ${w.in_campaign_tz} ${prev.data!.campaign_timezone}`,
                      )
                      .join(", ")}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-panel-muted">No eligible contacts yet.</p>
            )}
            {prev.data.review ? (
              <p className="text-warning-ink">
                {prev.data.review} contact(s) have an unknown time zone and are held for review.
              </p>
            ) : null}
          </div>
        )}
      </Panel>
    </div>
  );
}

function AttemptsTab({ cfg, setC, ro }: TabP) {
  const ap = cfg.attempt_policy;
  const r = cfg.rules;
  return (
    <div className="flex flex-col gap-4">
      <Device
        title="Attempt policy"
        subtitle="Stored now, enforced by the Phase 14 dialer · never unlimited"
      >
        <div className="flex flex-wrap justify-center gap-x-8 gap-y-4">
          <Knob
            label="Max attempts"
            value={ap.max_attempts}
            min={1}
            max={5}
            step={1}
            defaultValue={3}
            disabled={ro}
            minLabel="1"
            maxLabel="5"
            onChange={(v) => setC("attempt_policy.max_attempts", v)}
          />
          <Knob
            label="Per day"
            value={ap.attempts_per_day}
            min={1}
            max={3}
            step={1}
            defaultValue={1}
            disabled={ro}
            minLabel="1"
            maxLabel="3"
            onChange={(v) => setC("attempt_policy.attempts_per_day", v)}
          />
          <Knob
            label="Min gap"
            value={ap.min_interval_hours}
            min={1}
            max={168}
            step={1}
            defaultValue={24}
            disabled={ro}
            format={(v) => `${v} h`}
            minLabel="1h"
            maxLabel="7d"
            onChange={(v) => setC("attempt_policy.min_interval_hours", v)}
          />
        </div>
      </Device>
      <fieldset className="flex flex-wrap gap-3">
        <legend className="mb-1 text-sm font-medium">Retry after these outcomes</legend>
        {DISPOSITIONS.map((k) => (
          <Checkbox
            key={k}
            label={k.replace(/_/g, " ")}
            checked={ap.retryable.includes(k)}
            disabled={ro || NEVER_RETRY.includes(k)}
            onChange={(e) => {
              setC(
                "attempt_policy.retryable",
                e.target.checked
                  ? [...ap.retryable, k]
                  : ap.retryable.filter((x: string) => x !== k),
              );
              if (e.target.checked)
                setC(
                  "attempt_policy.non_retryable",
                  ap.non_retryable.filter((x: string) => x !== k),
                );
            }}
          />
        ))}
      </fieldset>
      <p className="text-xs text-panel-muted">
        Never retried: {NEVER_RETRY.map((x) => x.replace(/_/g, " ")).join(", ")}.
      </p>
      <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
        <Select
          label="Contact order"
          value={ap.priority_strategy}
          disabled={ro}
          onChange={(e) => setC("attempt_policy.priority_strategy", e.target.value)}
          options={[
            { value: "crm_priority", label: "CRM priority, then oldest" },
            { value: "created_at", label: "Oldest lead first" },
            { value: "list_order", label: "Audience list order" },
          ]}
        />
        <Select
          label="Campaign priority"
          value={ap.campaign_priority}
          disabled={ro}
          onChange={(e) => setC("attempt_policy.campaign_priority", e.target.value)}
          options={["low", "normal", "high"].map((x) => ({ value: x, label: x }))}
        />
        <Input
          label="Daily cap (optional)"
          type="number"
          min={1}
          value={ap.daily_cap ?? ""}
          disabled={ro}
          onChange={(e) =>
            setC("attempt_policy.daily_cap", e.target.value ? Number(e.target.value) : null)
          }
        />
      </div>
      <h3 className="text-sm font-semibold">Rules</h3>
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        <Input
          label="Qualification criteria (comma separated)"
          value={r.qualification.join(", ")}
          disabled={ro}
          onChange={(e) =>
            setC(
              "rules.qualification",
              e.target.value
                .split(",")
                .map((x) => x.trim())
                .filter(Boolean),
            )
          }
        />
        <Input
          label="Disqualification criteria (comma separated)"
          value={r.disqualification.join(", ")}
          disabled={ro}
          onChange={(e) =>
            setC(
              "rules.disqualification",
              e.target.value
                .split(",")
                .map((x) => x.trim())
                .filter(Boolean),
            )
          }
        />
        <Input
          label="Handoff conditions"
          value={r.handoff}
          disabled={ro}
          maxLength={500}
          onChange={(e) => setC("rules.handoff", e.target.value)}
        />
        <Input
          label="Escalation policy"
          value={r.escalation}
          disabled={ro}
          maxLength={500}
          onChange={(e) => setC("rules.escalation", e.target.value)}
        />
        <Input
          label="Follow-up rule"
          value={r.follow_up}
          disabled={ro}
          maxLength={500}
          onChange={(e) => setC("rules.follow_up", e.target.value)}
        />
        <Input
          label="Restricted actions (comma separated)"
          value={r.restricted_actions.join(", ")}
          disabled={ro}
          onChange={(e) =>
            setC(
              "rules.restricted_actions",
              e.target.value
                .split(",")
                .map((x) => x.trim())
                .filter(Boolean),
            )
          }
        />
      </div>
    </div>
  );
}

function ReviewTab({
  d,
  dirty,
  busy,
  run,
}: {
  d: CampaignDetail;
  dirty: boolean;
  busy: string | null;
  run: (l: string, fn: () => Promise<unknown>) => void;
}) {
  const { tid, cs, can } = useCampaigns();
  const [comment, setComment] = useState("");
  const [ack, setAck] = useState(false);
  const approvals = useResource(
    tid ? `${tid}:campaign-approvals:${d.id}:${d.revision}:${d.status}` : null,
    useCallback((s: AbortSignal) => cs!.approvals(d.id, { signal: s }), [cs, d.id]),
  );
  const v = d.last_validation;
  const warnings = v?.checks.filter((c) => c.severity === "warning") ?? [];
  const actionPerm: Record<string, boolean> = {
    submit: can.manage,
    approve: can.approve,
    reject: can.approve,
    schedule: can.operate,
    pause: can.operate,
    resume: can.operate,
    cancel: can.operate,
    archive: can.operate,
  };
  const order = ["submit", "approve", "reject", "schedule", "pause", "resume", "cancel", "archive"];
  const possible = order.filter(
    (a) =>
      d.allowed_actions.includes(a) ||
      (actionPerm[a] === false &&
        ["approve", "reject"].includes(a) &&
        d.status === "pending_approval"),
  );
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
      <div className="flex flex-col gap-3">
        {!v ? (
          <EmptyState
            compact
            title="Not validated yet"
            description="Validate to run the readiness checks and freeze a version."
          />
        ) : (
          <>
            <p className="flex items-center gap-2 text-sm">
              {v.status === "passed" ? (
                <CheckCircle2 size={16} className="text-success-ink" aria-hidden="true" />
              ) : (
                <CircleAlert
                  size={16}
                  className={v.status === "blocked" ? "text-danger-ink" : "text-warning-ink"}
                  aria-hidden="true"
                />
              )}
              <span className="font-medium capitalize">{v.status}</span>
              {d.current_version && !d.current_version.matches_configuration ? (
                <Badge tone="warning">changed since</Badge>
              ) : null}
            </p>
            <ul className="flex flex-col gap-1.5" aria-label="Readiness checks">
              {v.checks.map((c) => (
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
          </>
        )}
      </div>
      <div className="flex flex-col gap-3">
        <Panel title="Approval & lifecycle" icon={<Send size={16} />}>
          <Input
            label="Comment (required to reject)"
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            maxLength={1000}
          />
          {warnings.length && d.status === "ready" ? (
            <div className="mt-2">
              <Checkbox
                label={`I reviewed the ${warnings.length} warning(s)`}
                checked={ack}
                onChange={(e) => setAck(e.target.checked)}
              />
            </div>
          ) : null}
          <div className="mt-3 flex flex-wrap gap-2">
            {possible.length === 0 ? (
              <p className="text-sm text-panel-muted">No actions available in this state.</p>
            ) : (
              possible.map((a) => (
                <Button
                  key={a}
                  size="sm"
                  variant={
                    a === "cancel"
                      ? "danger"
                      : a === "approve" || a === "submit"
                        ? "primary"
                        : "secondary"
                  }
                  loading={busy === a}
                  leadingIcon={
                    a === "pause" ? (
                      <Pause size={13} />
                    ) : a === "resume" ? (
                      <Play size={13} />
                    ) : a === "cancel" ? (
                      <Ban size={13} />
                    ) : undefined
                  }
                  disabledReason={
                    !actionPerm[a]
                      ? `Needs the campaigns ${a === "approve" || a === "reject" ? "approve" : a === "submit" ? "manage" : "operate"} permission.`
                      : dirty
                        ? "Save first."
                        : a === "submit" && warnings.length && !ack
                          ? "Acknowledge the warnings first."
                          : a === "reject" && !comment.trim()
                            ? "Write what needs to change."
                            : undefined
                  }
                  onClick={() =>
                    run(a, () =>
                      cs!.act(d.id, ACTION_PATH[a] ?? a, {
                        comment: comment || undefined,
                        acknowledge_warnings: ack,
                      }),
                    )
                  }
                >
                  {ACTION_LABEL[a]}
                </Button>
              ))
            )}
          </div>
          <p className="mt-2 text-xs text-panel-muted">
            Approval applies to the validated version and audience snapshot. Any material change
            withdraws it. Scheduling stores the plan only: no calls are placed before Phase 14.
          </p>
        </Panel>
        <Panel title="Approval history">
          {!approvals.data?.length ? (
            <p className="text-sm text-panel-muted">Nothing yet.</p>
          ) : (
            <ul className="flex flex-col gap-1.5 text-sm">
              {approvals.data.map((a, i) => (
                <li key={i}>
                  <Badge
                    tone={
                      a.decision === "approved" || a.decision === "auto_approved"
                        ? "success"
                        : a.decision === "rejected" || a.decision === "invalidated"
                          ? "warning"
                          : "neutral"
                    }
                  >
                    {a.decision.replace(/_/g, " ")}
                  </Badge>{" "}
                  <span className="text-xs text-panel-muted">{relativeTime(a.at)}</span>
                  {a.comment ? <span className="block text-xs">“{a.comment}”</span> : null}
                </li>
              ))}
            </ul>
          )}
        </Panel>
        <Panel title="Fixed safety rules">
          <ul className="list-disc pl-5 text-xs text-panel-muted">
            {d.safety.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ul>
        </Panel>
      </div>
    </div>
  );
}

function MonitorTab({
  d,
  run,
  onDuplicated,
}: {
  d: CampaignDetail;
  run: (l: string, fn: () => Promise<unknown>) => void;
  onDuplicated: (id: string) => void;
}) {
  const { tid, cs, can } = useCampaigns();
  const activity = useResource(
    tid ? `${tid}:campaign-activity:${d.id}:${d.revision}:${d.status}` : null,
    useCallback((s: AbortSignal) => cs!.activity(d.id, { signal: s }), [cs, d.id]),
  );
  const [saved, setSaved] = useState<string | null>(null);
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-2">
      <Panel title="Execution">
        <Device title="Execution" subtitle="Auto dialer (Phase 14)">
          <div className="grid grid-cols-2 gap-2">
            <Readout
              label="Campaign"
              value={d.status.replace(/_/g, " ")}
              tone={d.status === "active" ? "ok" : d.status === "paused" ? "warn" : undefined}
            />
            <Readout label="Approved" value={d.approved_version_id ? "Yes" : "No"} />
          </div>
          <p className="mt-2 text-[11px] text-[var(--dev-muted)]">{d.execution.reason}</p>
        </Device>
        <div className="mt-3">
          <Link
            href={`/campaigns/${d.id}/execution`}
            className="inline-flex items-center gap-2 rounded-[var(--radius-sm)] bg-primary px-3 py-1.5 text-sm font-medium text-white hover:bg-primary-hover"
          >
            <PhoneOutgoing size={14} aria-hidden /> Open execution console
          </Link>
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          <Button
            size="sm"
            variant="secondary"
            leadingIcon={<Copy size={14} />}
            disabledReason={can.manage ? undefined : "Needs the campaigns manage permission."}
            onClick={() =>
              run("dup", async () =>
                onDuplicated((await cs!.duplicate(d.id, `${d.name} copy`.slice(0, 120))).id),
              )
            }
          >
            Duplicate
          </Button>
          <Button
            size="sm"
            variant="secondary"
            leadingIcon={<LayoutTemplate size={14} />}
            disabledReason={can.manage ? undefined : "Needs the campaigns manage permission."}
            onClick={() =>
              run("tpl", async () => {
                await cs!.createTemplate({
                  name: `${d.name} template`.slice(0, 120),
                  from_campaign_id: d.id,
                });
                setSaved("Saved as a template (no contact data).");
              })
            }
          >
            Save as template
          </Button>
        </div>
        {saved ? (
          <p className="mt-2 text-sm text-success-ink" role="status">
            {saved}
          </p>
        ) : null}
      </Panel>
      <Panel title="Activity">
        {!activity.data ? (
          <Skeleton className="h-24" />
        ) : (
          <ol className="flex flex-col gap-1.5 text-sm" aria-label="Campaign activity">
            {activity.data.map((a, i) => (
              <li key={i}>
                <span className="font-medium">{a.action.replace(/_/g, " ")}</span>
                {a.to ? (
                  <span className="text-panel-muted">
                    {" "}
                    {a.from ? `${a.from.replace(/_/g, " ")} → ` : ""}
                    {a.to.replace(/_/g, " ")}
                  </span>
                ) : null}
                <span className="ml-2 text-xs text-panel-muted">{relativeTime(a.at)}</span>
              </li>
            ))}
          </ol>
        )}
      </Panel>
    </div>
  );
}
