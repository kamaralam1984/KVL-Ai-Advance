"use client";

import { FlaskConical, GitCompare, ListChecks, Plus, Settings2, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, useCallback, useState } from "react";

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
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import { useResource } from "@/features/crm/use-resource";
import { relativeTime } from "@/features/dashboard/format";
import type { TestCapabilities, TestRun, TestSessionRow } from "@/lib/api/contracts";

import { CATEGORY_LABEL, STATUS_TONE, useTesting } from "./use-testing";

const TABS = ["overview", "new", "sessions", "scenarios", "suites", "compare", "settings"] as const;
type Tab = (typeof TABS)[number];

export function TestingLab() {
  const { can } = useTesting();
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const raw = params.get("tab");
  const tab: Tab = (TABS as readonly string[]).includes(raw ?? "") ? (raw as Tab) : "overview";
  const setTab = (id: string) => router.replace(`${pathname}?tab=${id}`, { scroll: false });
  if (!can.view) {
    return (
      <EmptyState
        title="The Testing Lab isn't available for your role"
        description="Ask a workspace admin for access."
      />
    );
  }
  return (
    <Tabs
      label="Testing Lab sections"
      surface="shell"
      value={tab}
      onValueChange={setTab}
      items={[
        { id: "overview", label: "Overview", content: <Overview onOpen={setTab} /> },
        { id: "new", label: "New test", content: <NewTest />, disabled: !can.run },
        { id: "sessions", label: "Sessions", content: <Sessions /> },
        { id: "scenarios", label: "Scenarios", content: <Scenarios /> },
        { id: "suites", label: "Suites", content: <Suites /> },
        { id: "compare", label: "Compare", content: <Compare /> },
        { id: "settings", label: "Settings", content: <LabSettings /> },
      ]}
    />
  );
}

// ------------------------------------------------------------------ shared bits

export function Capabilities({ caps }: { caps: TestCapabilities }) {
  const row = (label: string, ok: boolean, detail: string | null) => (
    <li className="flex flex-wrap items-center gap-2">
      <Badge tone={ok ? "success" : "warning"}>{ok ? "Available" : "Unavailable"}</Badge>
      <span>{label}</span>
      {detail ? <span className="text-xs text-panel-muted">{detail}</span> : null}
    </li>
  );
  return (
    <ul className="flex flex-col gap-1.5 text-sm" aria-label="Test capabilities">
      {row("Text simulation (platform checks)", caps.text_simulation.available, null)}
      {row("Model replies", caps.text_simulation.model_replies, caps.text_simulation.reason)}
      {row(
        `Voice input · ${caps.voice_input.mode}`,
        caps.voice_input.available,
        caps.voice_input.reason,
      )}
      {row(
        `Voice output · ${caps.voice_output.format}`,
        caps.voice_output.available,
        caps.voice_output.reason,
      )}
      <li className="text-xs text-panel-muted">
        Not tested here: {caps.not_supported.join(", ")}. Real calls: {caps.calls}.
      </li>
    </ul>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-[var(--radius-md)] border border-panel-border p-3">
      <p className="text-xs text-panel-muted">{label}</p>
      <p className="text-xl font-semibold tabular">{value}</p>
    </div>
  );
}

export function SessionTable({ rows, caption }: { rows: TestSessionRow[]; caption: string }) {
  return (
    <TableShell
      caption={caption}
      columns={[
        { key: "name", header: "Session" },
        { key: "mode", header: "Mode", width: "w-[6rem]", className: "hidden sm:table-cell" },
        { key: "status", header: "Status", width: "w-[8rem]" },
        { key: "when", header: "Started", align: "right", width: "w-[7rem]" },
      ]}
      isEmpty={rows.length === 0}
      empty={
        <EmptyState compact title="No test sessions yet" description="Start one from New test." />
      }
    >
      {rows.map((s) => (
        <tr key={s.id} className="border-b border-panel-border last:border-0">
          <td className="px-2 py-2">
            <Link
              href={`/testing-lab/sessions/${s.id}`}
              className="font-medium hover:text-primary-ink"
            >
              {s.name}
            </Link>
            <p className="text-xs text-panel-muted">
              {s.agent_source === "draft_snapshot" ? "Draft snapshot" : `v${s.agent_version}`}
              {s.scenario ? ` · ${s.scenario}` : ""}
            </p>
          </td>
          <td className="hidden px-2 py-2 text-xs sm:table-cell">{s.mode}</td>
          <td className="px-2 py-2">
            <Badge tone={STATUS_TONE[s.status] ?? "neutral"}>{s.status}</Badge>
            {s.end_reason ? <p className="text-[11px] text-panel-muted">{s.end_reason}</p> : null}
          </td>
          <td className="px-2 py-2 text-right text-xs text-panel-muted">
            {relativeTime(s.created_at)}
          </td>
        </tr>
      ))}
    </TableShell>
  );
}

export function RunTable({ rows }: { rows: TestRun[] }) {
  return (
    <TableShell
      caption="Suite runs"
      columns={[
        { key: "suite", header: "Run" },
        { key: "status", header: "Status", width: "w-[8rem]" },
        { key: "result", header: "Result", className: "hidden sm:table-cell" },
        { key: "when", header: "Started", align: "right", width: "w-[7rem]" },
      ]}
      isEmpty={rows.length === 0}
      empty={<EmptyState compact title="No suite runs yet" />}
    >
      {rows.map((r) => {
        const counts = (r.summary.counts ?? {}) as Record<string, number>;
        return (
          <tr key={r.id} className="border-b border-panel-border last:border-0">
            <td className="px-2 py-2">
              <Link
                href={`/testing-lab/runs/${r.id}`}
                className="font-medium hover:text-primary-ink"
              >
                {r.suite} · v{r.agent_version}
              </Link>
            </td>
            <td className="px-2 py-2">
              <Badge tone={STATUS_TONE[r.status] ?? "neutral"}>{r.status}</Badge>
            </td>
            <td className="hidden px-2 py-2 text-xs sm:table-cell">
              {Object.entries(counts)
                .map(([k, v]) => `${v} ${k}`)
                .join(" · ") || "—"}
            </td>
            <td className="px-2 py-2 text-right text-xs text-panel-muted">
              {relativeTime(r.created_at)}
            </td>
          </tr>
        );
      })}
    </TableShell>
  );
}

// ------------------------------------------------------------------ overview

function Overview({ onOpen }: { onOpen: (tab: string) => void }) {
  const { tid, lab, can } = useTesting();
  const ov = useResource(
    tid ? `${tid}:testing:overview` : null,
    useCallback((s: AbortSignal) => lab!.overview({ signal: s }), [lab]),
  );
  if (ov.error)
    return (
      <ErrorState
        title="Couldn’t load the Testing Lab"
        description={ov.error}
        onRetry={ov.reload}
      />
    );
  if (!ov.data) return <Skeleton className="h-64" />;
  const d = ov.data;
  const total = Object.values(d.sessions).reduce((a, b) => a + b, 0);
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
      <div className="flex min-w-0 flex-col gap-4">
        <Panel title={`Last ${d.window_days} days`} icon={<FlaskConical size={16} />}>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Stat label="Test sessions" value={String(total)} />
            <Stat label="Passed" value={String(d.evaluations.passed ?? 0)} />
            <Stat label="Failed" value={String(d.evaluations.failed ?? 0)} />
            <Stat label="Critical failures" value={String(d.critical_failures)} />
          </div>
          <p className="mt-2 text-xs text-panel-muted">
            {d.sessions_today} of {d.daily_limit} sessions used in the last 24 hours. Counts come
            from stored evaluations only.
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button
              size="sm"
              leadingIcon={<Plus size={14} />}
              disabledReason={can.run ? undefined : "Needs the testing run permission."}
              onClick={() => onOpen("new")}
            >
              New test
            </Button>
            <Button size="sm" variant="secondary" onClick={() => onOpen("scenarios")}>
              Scenarios
            </Button>
            <Button size="sm" variant="secondary" onClick={() => onOpen("suites")}>
              Suites
            </Button>
          </div>
        </Panel>
        <Panel title="Recent sessions">
          <SessionTable rows={d.recent_sessions} caption="Recent test sessions" />
        </Panel>
        <Panel title="Recent suite runs" icon={<ListChecks size={16} />}>
          <RunTable rows={d.recent_runs} />
        </Panel>
      </div>
      <Panel title="Sandbox & capabilities" icon={<ShieldCheck size={16} />}>
        <Capabilities caps={d.capabilities} />
        <p className="mt-3 text-xs text-panel-muted">
          The Testing Lab never places calls, sends messages or writes CRM data. Agents have no
          tools yet, so any tool call is denied and logged.
        </p>
      </Panel>
    </div>
  );
}

// ------------------------------------------------------------------ new test (12.2)

function NewTest() {
  const { tid, lab, can } = useTesting();
  const router = useRouter();
  const agents = useResource(
    tid ? `${tid}:testing:agents` : null,
    useCallback((s: AbortSignal) => lab!.agents({ signal: s }), [lab]),
  );
  const scenarios = useResource(
    tid ? `${tid}:testing:scenarios:active` : null,
    useCallback(
      (s: AbortSignal) => lab!.scenarios(new URLSearchParams({ status: "active" }), { signal: s }),
      [lab],
    ),
  );
  const [agentId, setAgentId] = useState("");
  const [version, setVersion] = useState("");
  const [mode, setMode] = useState<"text" | "voice" | "scenario">("text");
  const [scenarioId, setScenarioId] = useState("");
  const [model, setModel] = useState<"claude-opus-5-5" | "claude-haiku-5-5">("claude-opus-5-5");
  const [ack, setAck] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!agents.data)
    return agents.error ? (
      <ErrorState title="Couldn’t load agents" description={agents.error} />
    ) : (
      <Skeleton className="h-64" />
    );
  const agent = agents.data.find((a) => a.id === agentId) ?? agents.data[0];
  const versions = agent?.versions ?? [];
  const chosen =
    version ||
    (versions.find((v) => v.current)?.id ?? versions[0]?.id ?? (can.draft ? "draft" : ""));
  const reason = !agent
    ? "Create an agent first (AI Agents)."
    : !chosen
      ? "This agent has no published version."
      : mode === "scenario" && !scenarioId
        ? "Choose a scenario."
        : !ack
          ? "Confirm the safety notice."
          : undefined;
  async function launch(e: FormEvent) {
    e.preventDefault();
    if (!lab || !agent || reason) return;
    setBusy(true);
    setError(null);
    try {
      const s = await lab.createSession({
        agent_id: agent.id,
        ...(chosen === "draft" ? { use_draft: true } : { version_id: chosen }),
        mode,
        scenario_id: scenarioId || null,
        llm_model: model,
        acknowledge_safety: ack,
      });
      router.push(`/testing-lab/sessions/${s.id}`);
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Panel title="New test session" icon={<FlaskConical size={16} />}>
      {agents.data.length === 0 ? (
        <EmptyState
          compact
          title="No agents yet"
          description="Create and publish an agent under AI Agents first."
        />
      ) : (
        <form className="flex flex-col gap-3" onSubmit={launch}>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <Select
              label="1 · Agent"
              value={agent?.id ?? ""}
              onChange={(e) => {
                setAgentId(e.target.value);
                setVersion("");
              }}
              options={agents.data.map((a) => ({ value: a.id, label: `${a.name} (${a.status})` }))}
            />
            <Select
              label="2 · Version (immutable)"
              value={chosen}
              onChange={(e) => setVersion(e.target.value)}
              options={[
                ...versions.map((v) => ({
                  value: v.id,
                  label: `v${v.version_number}${v.current ? " · live" : ""}`,
                })),
                ...(can.draft
                  ? [{ value: "draft", label: "Current draft (frozen snapshot)" }]
                  : []),
              ]}
            />
            <Select
              label="3 · Mode"
              value={mode}
              onChange={(e) => setMode(e.target.value as typeof mode)}
              options={[
                { value: "text", label: "Text simulation" },
                { value: "voice", label: "Voice simulation (push-to-talk)" },
                { value: "scenario", label: "Scenario-driven" },
              ]}
            />
            <Select
              label="4 · Scenario"
              value={scenarioId}
              onChange={(e) => setScenarioId(e.target.value)}
              options={[
                { value: "", label: "Blank (manual)" },
                ...(scenarios.data ?? []).map((s) => ({
                  value: s.id,
                  label: `${s.name} · ${CATEGORY_LABEL[s.category] ?? s.category}`,
                })),
              ]}
            />
            <Select
              label="5 · Model"
              value={model}
              onChange={(e) => setModel(e.target.value as typeof model)}
              options={[
                { value: "claude-opus-5-5", label: "Claude Opus 5.5 (same as calls)" },
                { value: "claude-haiku-5-5", label: "Claude Haiku 5.5 (faster)" },
              ]}
            />
          </div>
          {agent ? (
            <p className="text-xs text-panel-muted">
              {agent.kb_collections} knowledge collection(s) ·{" "}
              {agent.voice_bound
                ? "voice profile bound"
                : "no voice profile (voice output unavailable)"}
            </p>
          ) : null}
          <fieldset className="rounded-[var(--radius-md)] border border-panel-border p-3 text-sm">
            <legend className="px-1 font-medium">6 · Safety</legend>
            <ul className="mb-2 list-disc pl-5 text-xs text-panel-muted">
              <li>
                No real calls, messages or CRM changes. The session is marked as a test everywhere.
              </li>
              <li>Use synthetic data only; long numbers are masked before storage.</li>
              <li>
                Voice mode uses your microphone only when you hold Record; recordings are
                transcribed and not stored.
              </li>
              <li>Model and voice provider usage counts against workspace quotas.</li>
            </ul>
            <Checkbox
              label="I understand this is a test session"
              checked={ack}
              onChange={(e) => setAck(e.target.checked)}
            />
          </fieldset>
          {error ? <FormAlert tone="error">{error}</FormAlert> : null}
          <div>
            <Button
              type="submit"
              loading={busy}
              disabledReason={reason}
              leadingIcon={<FlaskConical size={14} />}
            >
              7 · Launch test
            </Button>
          </div>
        </form>
      )}
    </Panel>
  );
}

// ------------------------------------------------------------------ sessions

function Sessions() {
  const { tid, lab } = useTesting();
  const [status, setStatus] = useState("");
  const [mode, setMode] = useState("");
  const qs = new URLSearchParams();
  if (status) qs.set("status", status);
  if (mode) qs.set("mode", mode);
  const key = qs.toString();
  const list = useResource(
    tid ? `${tid}:testing:sessions:${key}` : null,
    useCallback(
      (s: AbortSignal) => lab!.sessions(new URLSearchParams(key), { signal: s }),
      [lab, key],
    ),
  );
  return (
    <Panel title="Test sessions">
      <div className="mb-3 grid grid-cols-2 gap-2 sm:max-w-md">
        <Select
          label="Status"
          value={status}
          onChange={(e) => setStatus(e.target.value)}
          options={[
            { value: "", label: "Any" },
            ...["active", "completed", "stopped", "failed"].map((x) => ({ value: x, label: x })),
          ]}
        />
        <Select
          label="Mode"
          value={mode}
          onChange={(e) => setMode(e.target.value)}
          options={[
            { value: "", label: "Any" },
            ...["text", "voice", "scenario", "suite"].map((x) => ({ value: x, label: x })),
          ]}
        />
      </div>
      {list.error ? (
        <ErrorState title="Couldn’t load sessions" description={list.error} onRetry={list.reload} />
      ) : !list.data ? (
        <Skeleton className="h-40" />
      ) : (
        <SessionTable rows={list.data} caption="Test sessions" />
      )}
    </Panel>
  );
}

// ------------------------------------------------------------------ scenarios

function Scenarios() {
  const { tid, lab, can } = useTesting();
  const router = useRouter();
  const [category, setCategory] = useState("");
  const [open, setOpen] = useState(false);
  const list = useResource(
    tid ? `${tid}:testing:scenarios:${category}` : null,
    useCallback(
      (s: AbortSignal) =>
        lab!.scenarios(new URLSearchParams(category ? { category } : {}), { signal: s }),
      [lab, category],
    ),
  );
  return (
    <Panel
      title="Scenario library"
      actions={
        <Button
          size="sm"
          leadingIcon={<Plus size={14} />}
          disabledReason={can.scenarios ? undefined : "Needs the scenario manage permission."}
          onClick={() => setOpen(true)}
        >
          New scenario
        </Button>
      }
    >
      <div className="mb-3 sm:max-w-xs">
        <Select
          label="Category"
          value={category}
          onChange={(e) => setCategory(e.target.value)}
          options={[
            { value: "", label: "All" },
            ...Object.entries(CATEGORY_LABEL).map(([v, l]) => ({ value: v, label: l })),
          ]}
        />
      </div>
      {list.error ? (
        <ErrorState
          title="Couldn’t load scenarios"
          description={list.error}
          onRetry={list.reload}
        />
      ) : !list.data ? (
        <Skeleton className="h-40" />
      ) : (
        <TableShell
          caption="Scenarios"
          columns={[
            { key: "name", header: "Scenario" },
            { key: "cat", header: "Category", className: "hidden sm:table-cell" },
            { key: "status", header: "Status", width: "w-[7rem]" },
            { key: "v", header: "Version", width: "w-[5rem]", className: "hidden md:table-cell" },
          ]}
          isEmpty={list.data.length === 0}
          empty={
            <EmptyState
              compact
              title="No scenarios yet"
              description="Scenarios are reusable caller scripts with expected behaviour."
            />
          }
        >
          {list.data.map((s) => (
            <tr key={s.id} className="border-b border-panel-border last:border-0">
              <td className="px-2 py-2">
                <Link
                  href={`/testing-lab/scenarios/${s.id}`}
                  className="font-medium hover:text-primary-ink"
                >
                  {s.name}
                </Link>
                <p className="text-xs text-panel-muted">
                  {s.script_turns} scripted turn(s) · {s.expectations} expectation(s)
                </p>
              </td>
              <td className="hidden px-2 py-2 text-xs sm:table-cell">
                {CATEGORY_LABEL[s.category] ?? s.category}
              </td>
              <td className="px-2 py-2">
                <Badge tone={STATUS_TONE[s.status] ?? "neutral"}>{s.status}</Badge>
              </td>
              <td className="hidden px-2 py-2 tabular md:table-cell">v{s.version_number}</td>
            </tr>
          ))}
        </TableShell>
      )}
      <NameDialog
        open={open}
        title="New scenario"
        onClose={() => setOpen(false)}
        onSubmit={async (name) => {
          const s = await lab!.createScenario({
            name,
            category: category || "happy_path",
            config: {},
          });
          router.push(`/testing-lab/scenarios/${s.id}`);
        }}
      />
    </Panel>
  );
}

export function NameDialog({
  open,
  title,
  onClose,
  onSubmit,
}: {
  open: boolean;
  title: string;
  onClose: () => void;
  onSubmit: (name: string) => Promise<void>;
}) {
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <Dialog open={open} onClose={onClose} title={title}>
      <form
        className="flex flex-col gap-3"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setError(null);
          try {
            await onSubmit(name.trim());
          } catch (err) {
            setError(describeError(err));
          } finally {
            setBusy(false);
          }
        }}
      >
        <Input
          label="Name"
          value={name}
          onChange={(e) => setName(e.target.value)}
          maxLength={120}
          required
        />
        {error ? <FormAlert tone="error">{error}</FormAlert> : null}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="submit"
            loading={busy}
            disabledReason={name.trim().length < 2 ? "Enter a name (2+ characters)." : undefined}
          >
            Create
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

// ------------------------------------------------------------------ suites

function Suites() {
  const { tid, lab, can } = useTesting();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [picked, setPicked] = useState<string[]>([]);
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const list = useResource(
    tid ? `${tid}:testing:suites` : null,
    useCallback((s: AbortSignal) => lab!.suites({ signal: s }), [lab]),
  );
  const scen = useResource(
    open && tid ? `${tid}:testing:scenarios:for-suite` : null,
    useCallback((s: AbortSignal) => lab!.scenarios(new URLSearchParams(), { signal: s }), [lab]),
  );
  return (
    <Panel
      title="Test suites"
      icon={<ListChecks size={16} />}
      actions={
        <Button
          size="sm"
          leadingIcon={<Plus size={14} />}
          disabledReason={can.scenarios ? undefined : "Needs the scenario manage permission."}
          onClick={() => setOpen(true)}
        >
          New suite
        </Button>
      }
    >
      {list.error ? (
        <ErrorState title="Couldn’t load suites" description={list.error} onRetry={list.reload} />
      ) : !list.data ? (
        <Skeleton className="h-32" />
      ) : list.data.length === 0 ? (
        <EmptyState
          compact
          title="No suites yet"
          description="A suite runs a set of scenarios against one agent version on the worker."
        />
      ) : (
        <ul className="flex flex-col gap-2">
          {list.data.map((s) => (
            <li
              key={s.id}
              className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--radius-md)] border border-panel-border p-3"
            >
              <div>
                <Link
                  href={`/testing-lab/suites/${s.id}`}
                  className="font-medium hover:text-primary-ink"
                >
                  {s.name}
                </Link>
                <p className="text-xs text-panel-muted">
                  {s.cases.length} scenario(s) · {String(s.configuration.llm_model ?? "")}
                </p>
              </div>
              <Badge tone={STATUS_TONE[s.status] ?? "neutral"}>{s.status}</Badge>
            </li>
          ))}
        </ul>
      )}
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title="New suite"
        description="Pick the scenarios to run together."
      >
        <div className="flex flex-col gap-3">
          <Input
            label="Suite name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={120}
          />
          <fieldset className="flex max-h-64 flex-col gap-1 overflow-auto">
            <legend className="mb-1 text-sm font-medium">Scenarios</legend>
            {(scen.data ?? []).map((s) => (
              <Checkbox
                key={s.id}
                label={s.name}
                checked={picked.includes(s.id)}
                onChange={(e) =>
                  setPicked((xs) =>
                    e.target.checked ? [...xs, s.id] : xs.filter((x) => x !== s.id),
                  )
                }
              />
            ))}
            {scen.data?.length === 0 ? (
              <p className="text-sm text-panel-muted">Create scenarios first.</p>
            ) : null}
          </fieldset>
          {error ? <FormAlert tone="error">{error}</FormAlert> : null}
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button
              disabledReason={
                name.trim().length < 2
                  ? "Enter a name."
                  : picked.length === 0
                    ? "Pick at least one scenario."
                    : undefined
              }
              onClick={async () => {
                setError(null);
                try {
                  const s = await lab!.createSuite({ name: name.trim(), scenario_ids: picked });
                  router.push(`/testing-lab/suites/${s.id}`);
                } catch (err) {
                  setError(describeError(err));
                }
              }}
            >
              Create suite
            </Button>
          </div>
        </div>
      </Dialog>
    </Panel>
  );
}

// ------------------------------------------------------------------ compare (12.8)

function Compare() {
  const { tid, lab } = useTesting();
  const suites = useResource(
    tid ? `${tid}:testing:suites` : null,
    useCallback((s: AbortSignal) => lab!.suites({ signal: s }), [lab]),
  );
  const [suiteId, setSuiteId] = useState("");
  const sid = suiteId || suites.data?.[0]?.id || "";
  const runs = useResource(
    tid && sid ? `${tid}:testing:runs:${sid}` : null,
    useCallback((s: AbortSignal) => lab!.suiteRuns(sid, { signal: s }), [lab, sid]),
  );
  const done = (runs.data ?? []).filter((r) => r.status === "completed");
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  const base = a || done[1]?.id || "";
  const cand = b || done[0]?.id || "";
  const opt = done.map((r) => ({
    value: r.id,
    label: `v${r.agent_version} · ${relativeTime(r.created_at)}`,
  }));
  return (
    <Panel title="Version comparison" icon={<GitCompare size={16} />}>
      <div className="mb-3 grid grid-cols-1 gap-2 sm:grid-cols-3">
        <Select
          label="Suite"
          value={sid}
          onChange={(e) => setSuiteId(e.target.value)}
          options={(suites.data ?? []).map((s) => ({ value: s.id, label: s.name }))}
        />
        <Select
          label="Baseline run"
          value={base}
          onChange={(e) => setA(e.target.value)}
          options={opt.length ? opt : [{ value: "", label: "No completed runs" }]}
        />
        <Select
          label="Candidate run"
          value={cand}
          onChange={(e) => setB(e.target.value)}
          options={opt.length ? opt : [{ value: "", label: "No completed runs" }]}
        />
      </div>
      {done.length < 2 ? (
        <EmptyState
          compact
          title="Need two completed runs"
          description="Run the same suite against two agent versions, then compare them here."
        />
      ) : base === cand ? (
        <p className="text-sm text-panel-muted">Pick two different runs.</p>
      ) : (
        <CompareResult base={base} cand={cand} />
      )}
    </Panel>
  );
}

function CompareResult({ base, cand }: { base: string; cand: string }) {
  const { tid, lab } = useTesting();
  const cmp = useResource(
    tid ? `${tid}:testing:compare:${base}:${cand}` : null,
    useCallback((s: AbortSignal) => lab!.compare(base, cand, { signal: s }), [lab, base, cand]),
  );
  if (cmp.error) return <ErrorState title="Couldn’t compare" description={cmp.error} />;
  if (!cmp.data) return <Skeleton className="h-32" />;
  return (
    <div className="flex flex-col gap-3">
      {cmp.data.warnings.map((w) => (
        <FormAlert key={w} tone="info">
          {w}
        </FormAlert>
      ))}
      <TableShell
        caption="Comparison by scenario"
        columns={[
          { key: "s", header: "Scenario" },
          { key: "a", header: "Baseline", width: "w-[7rem]" },
          { key: "b", header: "Candidate", width: "w-[7rem]" },
          { key: "c", header: "Change", width: "w-[7rem]" },
        ]}
        isEmpty={cmp.data.rows.length === 0}
        empty={<EmptyState compact title="No shared scenarios" />}
      >
        {cmp.data.rows.map((r) => (
          <tr key={r.scenario_id} className="border-b border-panel-border last:border-0">
            <td className="px-2 py-2">{r.scenario}</td>
            <td className="px-2 py-2">
              <Badge tone={STATUS_TONE[r.baseline] ?? "neutral"}>{r.baseline}</Badge>
            </td>
            <td className="px-2 py-2">
              <Badge tone={STATUS_TONE[r.candidate] ?? "neutral"}>{r.candidate}</Badge>
            </td>
            <td className="px-2 py-2">
              <Badge
                tone={
                  r.change === "regressed"
                    ? "danger"
                    : r.change === "improved"
                      ? "success"
                      : "neutral"
                }
              >
                {r.change}
              </Badge>
            </td>
          </tr>
        ))}
      </TableShell>
      <p className="text-xs text-panel-muted">{cmp.data.sample_note}</p>
    </div>
  );
}

// ------------------------------------------------------------------ settings

function LabSettings() {
  const { tid, lab, can } = useTesting();
  const [tick, setTick] = useState(0);
  const st = useResource(
    tid ? `${tid}:testing:settings:${tick}` : null,
    useCallback((s: AbortSignal) => lab!.settings({ signal: s }), [lab]),
  );
  if (!st.data) return <Skeleton className="h-40" />;
  return (
    <SettingsForm
      key={tick}
      initial={st.data}
      readOnly={!can.remove}
      onSaved={() => setTick((x) => x + 1)}
    />
  );
}

function SettingsForm({
  initial,
  readOnly,
  onSaved,
}: {
  initial: {
    retention_days: number;
    store_transcripts: boolean;
    export_enabled: boolean;
    weights: Record<string, number>;
    rubric_version: string;
  };
  readOnly: boolean;
  onSaved: () => void;
}) {
  const { lab } = useTesting();
  const [days, setDays] = useState(String(initial.retention_days));
  const [store, setStore] = useState(initial.store_transcripts);
  const [exp, setExp] = useState(initial.export_enabled);
  const [weights, setWeights] = useState<Record<string, number>>(initial.weights);
  const [msg, setMsg] = useState<{ tone: "error" | "success"; text: string } | null>(null);
  return (
    <Panel title="Testing Lab settings" icon={<Settings2 size={16} />}>
      <div className="flex max-w-xl flex-col gap-3">
        <Input
          label="Keep test sessions for (days)"
          type="number"
          min={1}
          max={365}
          value={days}
          disabled={readOnly}
          onChange={(e) => setDays(e.target.value)}
        />
        <Checkbox
          label="Store manual-session transcripts"
          checked={store}
          disabled={readOnly}
          onChange={(e) => setStore(e.target.checked)}
        />
        <Checkbox
          label="Allow exports (JSON/CSV, marked as simulation)"
          checked={exp}
          disabled={readOnly}
          onChange={(e) => setExp(e.target.checked)}
        />
        <fieldset className="grid grid-cols-2 gap-2 sm:grid-cols-5">
          <legend className="mb-1 text-sm font-medium">
            Rubric weights ({initial.rubric_version})
          </legend>
          {Object.entries(weights).map(([k, v]) => (
            <Input
              key={k}
              label={k}
              type="number"
              min={0}
              max={100}
              value={String(v)}
              disabled={readOnly}
              onChange={(e) => setWeights((w) => ({ ...w, [k]: Number(e.target.value) }))}
            />
          ))}
        </fieldset>
        <p className="text-xs text-panel-muted">
          Critical policy failures always fail a session, whatever the weights.
        </p>
        {msg ? <FormAlert tone={msg.tone}>{msg.text}</FormAlert> : null}
        <div>
          <Button
            disabledReason={
              readOnly ? "Needs the testing delete permission (owners and admins)." : undefined
            }
            onClick={async () => {
              setMsg(null);
              try {
                await lab!.saveSettings({
                  retention_days: Number(days),
                  store_transcripts: store,
                  export_enabled: exp,
                  weights,
                });
                onSaved();
              } catch (err) {
                setMsg({ tone: "error", text: describeError(err) });
              }
            }}
          >
            Save settings
          </Button>
        </div>
      </div>
    </Panel>
  );
}
