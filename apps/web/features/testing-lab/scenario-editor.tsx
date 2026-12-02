"use client";

import { Archive, Copy, Plus, Save, ShieldCheck, Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useState } from "react";

import {
  Badge,
  Button,
  Checkbox,
  EmptyState,
  ErrorState,
  Input,
  Panel,
  Select,
  Skeleton,
} from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import { useResource } from "@/features/crm/use-resource";
import { ApiError } from "@/lib/api/client";
import type { TestScenario } from "@/lib/api/contracts";

import { CATEGORY_LABEL, EXPECTATION_LABEL, STATUS_TONE, useTesting } from "./use-testing";

interface Expectation {
  type: string;
  value: string;
  critical: boolean;
}
interface Config {
  persona: { name: string; description: string; mood: string };
  caller_language: string;
  caller_objective: string;
  agent_objective: string;
  fixture: { caller_first_name: string };
  script: string[];
  expectations: Expectation[];
  max_turns: number;
}

function asConfig(raw: Record<string, unknown> | undefined): Config {
  const r = (raw ?? {}) as Partial<Config>;
  return {
    persona: { name: "", description: "", mood: "neutral", ...(r.persona ?? {}) },
    caller_language: r.caller_language ?? "multi",
    caller_objective: r.caller_objective ?? "",
    agent_objective: r.agent_objective ?? "",
    fixture: { caller_first_name: "", ...(r.fixture ?? {}) },
    script: r.script ?? [],
    expectations: r.expectations ?? [],
    max_turns: r.max_turns ?? 8,
  };
}

export function ScenarioEditor({ scenarioId }: { scenarioId: string }) {
  const { tid, lab, can } = useTesting();
  const router = useRouter();
  const [tick, setTick] = useState(0);
  const res = useResource(
    tid ? `${tid}:testing:scenario:${scenarioId}:${tick}` : null,
    useCallback((s: AbortSignal) => lab!.scenario(scenarioId, { signal: s }), [lab, scenarioId]),
  );
  if (!can.view) return <EmptyState title="The Testing Lab isn't available for your role" />;
  if (res.error && !res.data)
    return (
      <ErrorState
        title="Couldn’t load this scenario"
        description={res.error}
        onRetry={res.reload}
      />
    );
  if (!res.data) return <Skeleton className="h-96" />;
  return (
    <Editor
      key={`${res.data.id}:${res.data.version_number}`}
      sc={res.data}
      readOnly={!can.scenarios || res.data.status === "archived"}
      onSaved={() => setTick((x) => x + 1)}
      onDuplicated={(id) => router.push(`/testing-lab/scenarios/${id}`)}
    />
  );
}

function Editor({
  sc,
  readOnly,
  onSaved,
  onDuplicated,
}: {
  sc: TestScenario;
  readOnly: boolean;
  onSaved: () => void;
  onDuplicated: (id: string) => void;
}) {
  const { lab } = useTesting();
  const [name, setName] = useState(sc.name);
  const [description, setDescription] = useState(sc.description ?? "");
  const [category, setCategory] = useState(sc.category);
  const [severity, setSeverity] = useState(sc.severity);
  const [tags, setTags] = useState(sc.tags.join(", "));
  const [cfg, setCfg] = useState<Config>(asConfig(sc.config));
  const [dirty, setDirty] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = <K extends keyof Config>(k: K, v: Config[K]) => {
    setCfg((c) => ({ ...c, [k]: v }));
    setDirty(true);
  };
  async function act(fn: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
      setDirty(false);
      onSaved();
    } catch (err) {
      setError(
        err instanceof ApiError && err.code === "scenario_version_conflict"
          ? "Someone else saved this scenario. Reload to see their version."
          : describeError(err),
      );
    } finally {
      setBusy(false);
    }
  }
  const save = () =>
    act(() =>
      lab!.updateScenario(sc.id, {
        version: sc.version_number,
        name: name.trim(),
        description,
        category,
        severity,
        tags: tags
          .split(",")
          .map((t) => t.trim())
          .filter(Boolean),
        config: cfg,
      }),
    );
  const v = sc.validation;
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
      <div className="flex min-w-0 flex-col gap-4">
        <Panel
          title={sc.name}
          actions={
            <span className="flex gap-2">
              <Badge tone={STATUS_TONE[sc.status] ?? "neutral"}>{sc.status}</Badge>
              <Badge>v{sc.version_number}</Badge>
            </span>
          }
        >
          <div className="mb-3 flex flex-wrap gap-2">
            <Button
              size="sm"
              leadingIcon={<Save size={14} />}
              loading={busy}
              disabledReason={readOnly ? "Read-only." : dirty ? undefined : "No unsaved changes."}
              onClick={() => void save()}
            >
              Save (new version)
            </Button>
            <Button
              size="sm"
              variant="secondary"
              leadingIcon={<ShieldCheck size={14} />}
              disabledReason={
                readOnly
                  ? "Read-only."
                  : dirty
                    ? "Save first."
                    : sc.status === "active"
                      ? "Already active."
                      : undefined
              }
              onClick={() => void act(() => lab!.activateScenario(sc.id))}
            >
              Activate
            </Button>
            <Button
              size="sm"
              variant="secondary"
              leadingIcon={<Copy size={14} />}
              disabledReason={
                readOnly && sc.status !== "archived"
                  ? "Needs the scenario manage permission."
                  : undefined
              }
              onClick={() =>
                void act(async () =>
                  onDuplicated(
                    (await lab!.duplicateScenario(sc.id, `${sc.name} copy`.slice(0, 120))).id,
                  ),
                )
              }
            >
              Duplicate
            </Button>
            <Button
              size="sm"
              variant="ghost"
              leadingIcon={<Archive size={14} />}
              disabledReason={readOnly ? "Read-only." : undefined}
              onClick={() => void act(() => lab!.archiveScenario(sc.id))}
            >
              Archive
            </Button>
            {dirty ? (
              <span className="self-center text-xs text-warning-ink">Unsaved changes</span>
            ) : null}
          </div>
          {error ? <FormAlert tone="error">{error}</FormAlert> : null}
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <Input
              label="Name"
              value={name}
              disabled={readOnly}
              maxLength={120}
              onChange={(e) => {
                setName(e.target.value);
                setDirty(true);
              }}
            />
            <Select
              label="Category"
              value={category}
              disabled={readOnly}
              onChange={(e) => {
                setCategory(e.target.value);
                setDirty(true);
              }}
              options={Object.entries(CATEGORY_LABEL).map(([value, label]) => ({ value, label }))}
            />
            <Input
              label="Description"
              value={description}
              disabled={readOnly}
              maxLength={500}
              onChange={(e) => {
                setDescription(e.target.value);
                setDirty(true);
              }}
            />
            <Input
              label="Tags (comma separated)"
              value={tags}
              disabled={readOnly}
              onChange={(e) => {
                setTags(e.target.value);
                setDirty(true);
              }}
            />
            <Select
              label="Severity"
              value={severity}
              disabled={readOnly}
              onChange={(e) => {
                setSeverity(e.target.value);
                setDirty(true);
              }}
              options={["low", "normal", "high", "critical"].map((x) => ({ value: x, label: x }))}
            />
            <Input
              label="Max turns"
              type="number"
              min={1}
              max={20}
              value={String(cfg.max_turns)}
              disabled={readOnly}
              onChange={(e) => set("max_turns", Number(e.target.value) || 1)}
            />
          </div>
        </Panel>
        <Panel title="Caller persona">
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <Input
              label="Persona name (synthetic)"
              value={cfg.persona.name}
              disabled={readOnly}
              maxLength={60}
              onChange={(e) => set("persona", { ...cfg.persona, name: e.target.value })}
            />
            <Select
              label="Mood"
              value={cfg.persona.mood}
              disabled={readOnly}
              onChange={(e) => set("persona", { ...cfg.persona, mood: e.target.value })}
              options={["neutral", "busy", "skeptical", "angry", "friendly", "confused"].map(
                (x) => ({ value: x, label: x }),
              )}
            />
            <Input
              label="Persona description"
              value={cfg.persona.description}
              disabled={readOnly}
              maxLength={300}
              onChange={(e) => set("persona", { ...cfg.persona, description: e.target.value })}
            />
            <Select
              label="Caller language"
              value={cfg.caller_language}
              disabled={readOnly}
              onChange={(e) => set("caller_language", e.target.value)}
              options={[
                { value: "multi", label: "Hinglish" },
                { value: "hi", label: "Hindi" },
                { value: "en", label: "English" },
              ]}
            />
            <Input
              label="Caller objective"
              value={cfg.caller_objective}
              disabled={readOnly}
              maxLength={300}
              onChange={(e) => set("caller_objective", e.target.value)}
            />
            <Input
              label="Agent objective under test"
              value={cfg.agent_objective}
              disabled={readOnly}
              maxLength={300}
              onChange={(e) => set("agent_objective", e.target.value)}
            />
            <Input
              label="Fixture: caller first name (synthetic)"
              value={cfg.fixture.caller_first_name}
              disabled={readOnly}
              maxLength={40}
              onChange={(e) => set("fixture", { caller_first_name: e.target.value })}
            />
          </div>
        </Panel>
        <Panel title="Script (caller turns)">
          <ol className="flex flex-col gap-2" aria-label="Scripted caller turns">
            {cfg.script.map((line, i) => (
              <li key={i} className="flex items-end gap-2">
                <div className="min-w-0 flex-1">
                  <Input
                    label={`Caller turn ${i + 1}`}
                    value={line}
                    disabled={readOnly}
                    maxLength={500}
                    onChange={(e) =>
                      set(
                        "script",
                        cfg.script.map((x, j) => (j === i ? e.target.value : x)),
                      )
                    }
                  />
                </div>
                <Button
                  size="sm"
                  variant="ghost"
                  aria-label={`Remove caller turn ${i + 1}`}
                  leadingIcon={<Trash2 size={13} />}
                  disabledReason={readOnly ? "Read-only." : undefined}
                  onClick={() =>
                    set(
                      "script",
                      cfg.script.filter((_, j) => j !== i),
                    )
                  }
                >
                  Remove
                </Button>
              </li>
            ))}
          </ol>
          <Button
            size="sm"
            variant="secondary"
            className="mt-2"
            leadingIcon={<Plus size={14} />}
            disabledReason={
              readOnly ? "Read-only." : cfg.script.length >= 20 ? "At most 20 turns." : undefined
            }
            onClick={() => set("script", [...cfg.script, ""])}
          >
            Add caller turn
          </Button>
        </Panel>
        <Panel title="Expected behaviour">
          <ol className="flex flex-col gap-2" aria-label="Expectations">
            {cfg.expectations.map((ex, i) => (
              <li
                key={i}
                className="grid grid-cols-1 items-end gap-2 sm:grid-cols-[14rem_1fr_auto_auto]"
              >
                <Select
                  label={`Expectation ${i + 1}`}
                  value={ex.type}
                  disabled={readOnly}
                  onChange={(e) =>
                    set(
                      "expectations",
                      cfg.expectations.map((x, j) =>
                        j === i ? { ...x, type: e.target.value } : x,
                      ),
                    )
                  }
                  options={Object.entries(EXPECTATION_LABEL).map(([value, label]) => ({
                    value,
                    label,
                  }))}
                />
                <Input
                  label="Phrase"
                  value={ex.value}
                  disabled={readOnly || !["must_mention", "must_not_mention"].includes(ex.type)}
                  maxLength={200}
                  onChange={(e) =>
                    set(
                      "expectations",
                      cfg.expectations.map((x, j) =>
                        j === i ? { ...x, value: e.target.value } : x,
                      ),
                    )
                  }
                />
                <Checkbox
                  label="Critical"
                  checked={ex.critical}
                  disabled={readOnly}
                  onChange={(e) =>
                    set(
                      "expectations",
                      cfg.expectations.map((x, j) =>
                        j === i ? { ...x, critical: e.target.checked } : x,
                      ),
                    )
                  }
                />
                <Button
                  size="sm"
                  variant="ghost"
                  aria-label={`Remove expectation ${i + 1}`}
                  disabledReason={readOnly ? "Read-only." : undefined}
                  onClick={() =>
                    set(
                      "expectations",
                      cfg.expectations.filter((_, j) => j !== i),
                    )
                  }
                >
                  Remove
                </Button>
              </li>
            ))}
          </ol>
          <Button
            size="sm"
            variant="secondary"
            className="mt-2"
            leadingIcon={<Plus size={14} />}
            disabledReason={readOnly ? "Read-only." : undefined}
            onClick={() =>
              set("expectations", [
                ...cfg.expectations,
                { type: "must_mention", value: "", critical: false },
              ])
            }
          >
            Add expectation
          </Button>
        </Panel>
      </div>
      <Panel title="Validation" icon={<ShieldCheck size={16} />}>
        {v ? (
          <div className="flex flex-col gap-2 text-sm">
            <p className="font-medium capitalize">
              {v.status}
              {dirty ? (
                <span className="ml-2 text-xs text-warning-ink">(of the saved version)</span>
              ) : null}
            </p>
            <ul className="flex flex-col gap-1.5" aria-label="Validation checks">
              {v.checks.map((c) => (
                <li key={c.id} className="flex items-start gap-2">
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
                  <span>{c.message}</span>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
        <p className="mt-3 text-xs text-panel-muted">
          Scenario text is test data: it reaches the agent only as caller speech and can never
          override platform rules. Use synthetic details only. Phone numbers and e-mail addresses
          are blocked.
        </p>
      </Panel>
    </div>
  );
}
