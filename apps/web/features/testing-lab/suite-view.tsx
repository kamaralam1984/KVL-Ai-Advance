"use client";

import { Ban, Download, ListChecks, Play } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import {
  Badge,
  Button,
  EmptyState,
  ErrorState,
  Panel,
  Select,
  Skeleton,
  TableShell,
} from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import { useResource } from "@/features/crm/use-resource";
import { relativeTime } from "@/features/dashboard/format";

import { RunTable } from "./testing-lab";
import { download, newKey, STATUS_TONE, useTesting } from "./use-testing";

export function SuiteView({ suiteId }: { suiteId: string }) {
  const { tid, lab, can } = useTesting();
  const router = useRouter();
  const suite = useResource(
    tid ? `${tid}:testing:suite:${suiteId}` : null,
    useCallback((s: AbortSignal) => lab!.suite(suiteId, { signal: s }), [lab, suiteId]),
  );
  const runs = useResource(
    tid ? `${tid}:testing:suite-runs:${suiteId}` : null,
    useCallback((s: AbortSignal) => lab!.suiteRuns(suiteId, { signal: s }), [lab, suiteId]),
  );
  const agents = useResource(
    tid ? `${tid}:testing:agents` : null,
    useCallback((s: AbortSignal) => lab!.agents({ signal: s }), [lab]),
  );
  const [agentId, setAgentId] = useState("");
  const [versionId, setVersionId] = useState("");
  const [baseline, setBaseline] = useState("");
  const [key, setKey] = useState(newKey);
  const [error, setError] = useState<string | null>(null);
  if (!can.view) return <EmptyState title="The Testing Lab isn't available for your role" />;
  if (suite.error) return <ErrorState title="Couldn’t load this suite" description={suite.error} />;
  if (!suite.data || !agents.data) return <Skeleton className="h-64" />;
  const published = agents.data.filter((a) => a.versions.length);
  const agent = published.find((a) => a.id === agentId) ?? published[0];
  const version =
    versionId || agent?.versions.find((v) => v.current)?.id || agent?.versions[0]?.id || "";
  return (
    <div className="flex flex-col gap-4">
      <Panel
        title={suite.data.name}
        icon={<ListChecks size={16} />}
        actions={
          <Badge tone={STATUS_TONE[suite.data.status] ?? "neutral"}>{suite.data.status}</Badge>
        }
      >
        {suite.data.description ? (
          <p className="mb-2 text-sm text-panel-muted">{suite.data.description}</p>
        ) : null}
        <ol className="mb-3 list-decimal pl-5 text-sm">
          {suite.data.cases.map((c) => (
            <li key={c.scenario_id}>
              <Link
                className="hover:text-primary-ink"
                href={`/testing-lab/scenarios/${c.scenario_id}`}
              >
                {c.name}
              </Link>
            </li>
          ))}
        </ol>
        {published.length === 0 ? (
          <p className="text-sm text-panel-muted">
            Publish an agent first: suites run against immutable published versions.
          </p>
        ) : (
          <div className="grid grid-cols-1 gap-2 md:grid-cols-4 md:items-end">
            <Select
              label="Agent"
              value={agent?.id ?? ""}
              onChange={(e) => {
                setAgentId(e.target.value);
                setVersionId("");
              }}
              options={published.map((a) => ({ value: a.id, label: a.name }))}
            />
            <Select
              label="Version"
              value={version}
              onChange={(e) => setVersionId(e.target.value)}
              options={(agent?.versions ?? []).map((v) => ({
                value: v.id,
                label: `v${v.version_number}${v.current ? " · live" : ""}`,
              }))}
            />
            <Select
              label="Baseline run (optional)"
              value={baseline}
              onChange={(e) => setBaseline(e.target.value)}
              options={[
                { value: "", label: "None" },
                ...(runs.data ?? [])
                  .filter((r) => r.status === "completed")
                  .map((r) => ({
                    value: r.id,
                    label: `v${r.agent_version} · ${relativeTime(r.created_at)}`,
                  })),
              ]}
            />
            <Button
              leadingIcon={<Play size={14} />}
              disabledReason={
                can.run
                  ? suite.data.status === "active"
                    ? undefined
                    : "Archived suites cannot run."
                  : "Needs the testing run permission."
              }
              onClick={async () => {
                setError(null);
                try {
                  const r = await lab!.startRun(suiteId, {
                    agent_id: agent!.id,
                    version_id: version,
                    baseline_run_id: baseline || null,
                    idempotency_key: key,
                  });
                  setKey(newKey());
                  router.push(`/testing-lab/runs/${r.id}`);
                } catch (err) {
                  setError(describeError(err));
                }
              }}
            >
              Run suite
            </Button>
          </div>
        )}
        {error ? (
          <div className="mt-2">
            <FormAlert tone="error">{error}</FormAlert>
          </div>
        ) : null}
        <p className="mt-2 text-xs text-panel-muted">
          Runs are processed by the background worker one case at a time; each case is a scripted
          simulation plus evaluation.
        </p>
      </Panel>
      <Panel title="Runs">
        {runs.data ? <RunTable rows={runs.data} /> : <Skeleton className="h-24" />}
      </Panel>
    </div>
  );
}

export function RunView({ runId }: { runId: string }) {
  const { tid, lab, can } = useTesting();
  const [tick, setTick] = useState(0);
  const run = useResource(
    tid ? `${tid}:testing:run:${runId}:${tick}` : null,
    useCallback((s: AbortSignal) => lab!.run(runId, { signal: s }), [lab, runId]),
  );
  const [error, setError] = useState<string | null>(null);
  const activeRun = run.data && ["queued", "running"].includes(run.data.status);
  useEffect(() => {
    if (!activeRun) return;
    const id = setInterval(() => setTick((x) => x + 1), 3000);
    return () => clearInterval(id);
  }, [activeRun]);
  if (!can.view) return <EmptyState title="The Testing Lab isn't available for your role" />;
  if (run.error && !run.data)
    return <ErrorState title="Couldn’t load this run" description={run.error} />;
  if (!run.data) return <Skeleton className="h-64" />;
  const r = run.data;
  const sum = r.live_summary as {
    total: number;
    counts: Record<string, number>;
    critical_failures: number;
    mean_score: number | null;
    failure_clusters: Record<string, number>;
    score_definition: string;
  };
  return (
    <div className="flex flex-col gap-4">
      <Panel
        title={`${r.suite} · agent v${r.agent_version}`}
        icon={<ListChecks size={16} />}
        actions={
          <span className="flex gap-2">
            <Badge tone="info">TEST</Badge>
            <Badge tone={STATUS_TONE[r.status] ?? "neutral"}>{r.status}</Badge>
          </span>
        }
      >
        <div className="mb-3 flex flex-wrap gap-2">
          <Button
            size="sm"
            variant="secondary"
            leadingIcon={<Ban size={14} />}
            disabledReason={
              !can.run
                ? "Needs the testing run permission."
                : activeRun
                  ? undefined
                  : "The run has finished."
            }
            onClick={async () => {
              try {
                await lab!.cancelRun(r.id);
                setTick((x) => x + 1);
              } catch (err) {
                setError(describeError(err));
              }
            }}
          >
            Cancel run
          </Button>
          <Button
            size="sm"
            variant="ghost"
            leadingIcon={<Download size={14} />}
            disabledReason={can.export ? undefined : "Needs the testing export permission."}
            onClick={async () => {
              try {
                await download(await lab!.runReport(r.id, "csv"), `suite-run-${r.id}.csv`);
              } catch (err) {
                setError(describeError(err));
              }
            }}
          >
            CSV report
          </Button>
          <Button
            size="sm"
            variant="ghost"
            leadingIcon={<Download size={14} />}
            disabledReason={can.export ? undefined : "Needs the testing export permission."}
            onClick={async () => {
              try {
                await download(await lab!.runReport(r.id, "json"), `suite-run-${r.id}.json`);
              } catch (err) {
                setError(describeError(err));
              }
            }}
          >
            JSON report
          </Button>
        </div>
        {error ? <FormAlert tone="error">{error}</FormAlert> : null}
        <p className="text-sm" role="status" aria-live="polite">
          {sum.total} case(s):{" "}
          {Object.entries(sum.counts)
            .map(([k, v]) => `${v} ${k}`)
            .join(" · ") || "—"}{" "}
          · critical failures {sum.critical_failures} · mean score {sum.mean_score ?? "n/a"}
        </p>
        {Object.keys(sum.failure_clusters).length ? (
          <p className="mt-1 text-xs text-panel-muted">
            Most frequent failed checks (advisory):{" "}
            {Object.entries(sum.failure_clusters)
              .map(([k, v]) => `${k} ×${v}`)
              .join(", ")}
          </p>
        ) : null}
        <p className="mt-1 text-xs text-panel-muted">Score: {sum.score_definition}.</p>
      </Panel>
      <Panel title="Cases">
        <TableShell
          caption="Suite run cases"
          columns={[
            { key: "s", header: "Scenario" },
            { key: "st", header: "Status", width: "w-[8rem]" },
            { key: "sc", header: "Score", width: "w-[5rem]", className: "hidden sm:table-cell" },
            { key: "a", header: "Attempt", width: "w-[5rem]", className: "hidden md:table-cell" },
          ]}
          isEmpty={r.cases.length === 0}
          empty={<EmptyState compact title="No cases" />}
        >
          {r.cases.map((c) => (
            <tr key={c.id} className="border-b border-panel-border last:border-0">
              <td className="px-2 py-2">
                {c.session_id ? (
                  <Link
                    href={`/testing-lab/sessions/${c.session_id}`}
                    className="font-medium hover:text-primary-ink"
                  >
                    {c.scenario}
                  </Link>
                ) : (
                  <span className="font-medium">{c.scenario}</span>
                )}
                <span className="text-xs text-panel-muted"> · scenario v{c.scenario_version}</span>
                {c.error ? <p className="text-xs text-warning-ink">{c.error}</p> : null}
                {Array.isArray(c.result.critical_failures) && c.result.critical_failures.length ? (
                  <p className="text-xs text-danger-ink">
                    Critical: {(c.result.critical_failures as string[]).join(", ")}
                  </p>
                ) : null}
              </td>
              <td className="px-2 py-2">
                <Badge tone={STATUS_TONE[c.status] ?? "neutral"}>{c.status}</Badge>
              </td>
              <td className="hidden px-2 py-2 tabular sm:table-cell">
                {typeof c.result.score === "number" ? c.result.score : "—"}
              </td>
              <td className="hidden px-2 py-2 tabular md:table-cell">{c.attempt}</td>
            </tr>
          ))}
        </TableShell>
      </Panel>
    </div>
  );
}
