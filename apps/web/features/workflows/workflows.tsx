"use client";

import { Check, Copy, Plus, RotateCcw, Trash2, X } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { Device, Readout } from "@/components/device/device";
import { IndicatorLamp } from "@/components/device/peripherals";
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
  TableShell,
  Tabs,
  type TabItem,
} from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import type {
  Notifications,
  WfApproval,
  WfExecution,
  WfMetrics,
  WfSummary,
} from "@/lib/api/contracts";

import { EX_TONE, useStableResource, useWorkflows } from "./use-workflows";

export function WorkflowsHome() {
  const { can } = useWorkflows();
  const requested = useSearchParams()?.get("tab");
  const [tab, setTab] = useState(
    requested && ["workflows", "runs", "approvals", "endpoints", "inbox"].includes(requested)
      ? requested
      : "workflows",
  );
  if (!can.read)
    return (
      <EmptyState
        title="No access to workflows"
        description="Ask a workspace admin for workflow access."
      />
    );
  const items: TabItem[] = [
    { id: "workflows", label: "Workflows", content: <WorkflowList /> },
    ...(can.logs ? [{ id: "runs", label: "Executions", content: <Executions /> }] : []),
    { id: "approvals", label: "Approvals", content: <Approvals /> },
    { id: "endpoints", label: "Endpoints", content: <Endpoints /> },
    { id: "inbox", label: "My notifications", content: <Inbox /> },
  ];
  const boxed = items.map((it) => ({
    ...it,
    content: (
      <div className="kvl-plate rounded-[var(--radius-lg)] border border-panel-border bg-panel-surface p-3 text-panel-text sm:p-4">
        {it.content}
      </div>
    ),
  }));
  return (
    <Tabs label="Workflows" surface="shell" items={boxed} value={tab} onValueChange={setTab} />
  );
}

function WorkflowList() {
  const { tid, wf, can } = useWorkflows();
  const router = useRouter();
  const res = useStableResource<{ items: WfSummary[] }>(tid ? `wf-list:${tid}` : null, (signal) =>
    wf!.list({ signal }),
  );
  const [name, setName] = useState("");
  const [err, setErr] = useState<string | null>(null);
  if (res.error) return <ErrorState title="Couldn't load workflows" description={res.error} />;
  if (!res.data) return <Skeleton className="h-40" />;
  return (
    <div className="flex flex-col gap-3">
      {can.create ? (
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            wf!
              .create({ name })
              .then((w) => router.push(`/workflows/${w.id}`))
              .catch((x: unknown) => setErr(describeError(x)));
          }}
        >
          <div className="min-w-64 flex-1">
            <Input
              label="New workflow name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              maxLength={100}
            />
          </div>
          <Button
            type="submit"
            leadingIcon={<Plus size={14} />}
            disabledReason={name.trim() ? undefined : "Enter a name."}
          >
            Create workflow
          </Button>
        </form>
      ) : null}
      {err ? <FormAlert tone="error">{err}</FormAlert> : null}
      <TableShell
        caption="Workflows"
        columns={[
          { key: "n", header: "Workflow" },
          { key: "s", header: "Status", width: "w-28" },
          { key: "t", header: "Trigger" },
          { key: "r", header: "Last 7 days" },
        ]}
        isEmpty={res.data.items.length === 0}
        empty={<p className="px-2 py-3 text-sm text-panel-muted">No workflows yet.</p>}
      >
        {res.data.items.map((w) => (
          <tr key={w.id} className="border-b border-panel-border last:border-0">
            <td className="px-2 py-2">
              <Link className="font-medium underline" href={`/workflows/${w.id}`}>
                {w.name}
              </Link>
              <span className="block text-xs text-panel-muted">
                {w.published_version ? `v${w.published_version.number}` : "never published"} ·{" "}
                {w.owner ?? "—"}
              </span>
            </td>
            <td className="px-2 py-2">
              <Badge
                tone={
                  w.status === "published"
                    ? "success"
                    : w.status === "paused"
                      ? "warning"
                      : "neutral"
                }
              >
                {w.status}
              </Badge>
            </td>
            <td className="px-2 py-2 text-sm">
              {w.published_version?.trigger_event ??
                w.published_version?.trigger_type ??
                w.trigger ??
                "—"}
            </td>
            <td className="px-2 py-2 text-xs">
              {Object.entries(w.runs_7d)
                .map(([k, v]) => `${v} ${k.replace("_", " ")}`)
                .join(", ") || "no runs"}
            </td>
          </tr>
        ))}
      </TableShell>
    </div>
  );
}

function Executions() {
  const { tid, wf, can } = useWorkflows();
  const [status, setStatus] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const res = useStableResource<{ items: WfExecution[]; total: number }>(
    tid ? `wf-runs:${tid}:${status}` : null,
    (signal) => wf!.executions(status ? `status=${status}` : "", { signal }),
  );
  const met = useStableResource<WfMetrics>(tid ? `wf-metrics:${tid}` : null, (signal) =>
    wf!.metrics({ signal }),
  );
  return (
    <div className="flex flex-col gap-3">
      {met.data ? (
        <Device
          title="Automation monitor"
          subtitle={`Last ${met.data.window_days} days`}
          status={
            <span className="flex items-end gap-3">
              <IndicatorLamp
                color="green"
                on={(met.data.by_status.running ?? 0) + (met.data.by_status.queued ?? 0) > 0}
                label="Running"
                size={22}
              />
              <IndicatorLamp
                color="amber"
                on={met.data.pending_approvals > 0}
                label="Approvals"
                size={22}
                blink
              />
              <IndicatorLamp
                color="red"
                on={
                  (met.data.by_status.needs_attention ?? 0) +
                    (met.data.by_status.dead_letter ?? 0) >
                  0
                }
                label="Attention"
                size={22}
              />
            </span>
          }
        >
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
            <Readout
              label="Completed"
              value={String(met.data.by_status.completed ?? 0)}
              tone="ok"
            />
            <Readout
              label="Waiting"
              value={String(
                (met.data.by_status.waiting ?? 0) + (met.data.by_status.needs_approval ?? 0),
              )}
            />
            <Readout
              label="Failed"
              value={String(
                (met.data.by_status.failed ?? 0) + (met.data.by_status.dead_letter ?? 0),
              )}
              tone="bad"
            />
            <Readout
              label="Need attention"
              value={String(met.data.by_status.needs_attention ?? 0)}
              tone="warn"
            />
            <Readout
              label="Success rate"
              value={met.data.success_rate != null ? `${met.data.success_rate}%` : "—"}
            />
            <Readout label="Retries" value={String(met.data.retries)} />
          </div>
          <p className="mt-2 text-[11px] text-[var(--dev-muted)]">
            {met.data.definitions.success_rate}
          </p>
        </Device>
      ) : null}
      <div className="flex flex-wrap items-end gap-2">
        <div className="max-w-56">
          <Select
            label="Status"
            value={status}
            onChange={(e) => setStatus(e.target.value)}
            options={[
              { value: "", label: "All" },
              ...Object.keys(EX_TONE).map((s) => ({ value: s, label: s.replace("_", " ") })),
            ]}
          />
        </div>
        {can.exportLogs && tid ? (
          <a
            className="text-sm underline"
            href={`/api/v1/tenants/${tid}/workflow-executions/export.csv`}
            download
          >
            Export CSV
          </a>
        ) : null}
      </div>
      {res.error ? <ErrorState title="Couldn't load executions" description={res.error} /> : null}
      <TableShell
        caption="Executions"
        columns={[
          { key: "w", header: "Workflow" },
          { key: "s", header: "Status", width: "w-36" },
          { key: "d", header: "Detail" },
          { key: "a", header: "", width: "w-24" },
        ]}
        isEmpty={(res.data?.items.length ?? 0) === 0}
        empty={
          <p className="px-2 py-3 text-sm text-panel-muted">
            {res.data ? "No executions." : "Loading…"}
          </p>
        }
      >
        {(res.data?.items ?? []).map((x) => (
          <tr key={x.id} className="border-b border-panel-border last:border-0">
            <td className="px-2 py-2 text-sm">
              {x.workflow.name}{" "}
              <span className="text-xs text-panel-muted">
                v{x.version} · {x.source} · {new Date(x.created_at).toLocaleString()}
              </span>
            </td>
            <td className="px-2 py-2">
              <Badge tone={EX_TONE[x.status] ?? "neutral"}>{x.status.replace("_", " ")}</Badge>
            </td>
            <td className="px-2 py-2 text-xs">{x.failure_summary ?? x.wait_reason ?? ""}</td>
            <td className="px-2 py-2">
              <Button size="sm" variant="secondary" onClick={() => setOpen(x.id)}>
                Details
              </Button>
            </td>
          </tr>
        ))}
      </TableShell>
      {open ? (
        <ExecutionDialog id={open} onClose={() => setOpen(null)} onChanged={res.reload} />
      ) : null}
    </div>
  );
}

function ExecutionDialog({
  id,
  onClose,
  onChanged,
}: {
  id: string;
  onClose: () => void;
  onChanged: () => void;
}) {
  const { tid, wf, can } = useWorkflows();
  const res = useStableResource<WfExecution>(tid ? `wf-run:${tid}:${id}` : null, (signal) =>
    wf!.execution(id, { signal }),
  );
  const [reason, setReason] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const x = res.data;
  const act = (p: Promise<unknown>) =>
    p
      .then(() => {
        res.reload();
        onChanged();
      })
      .catch((e: unknown) => setErr(describeError(e)));
  return (
    <Dialog open onClose={onClose} title="Execution" className="w-[min(48rem,calc(100vw-2rem))]">
      {!x ? (
        <Skeleton className="h-40" />
      ) : (
        <div className="flex flex-col gap-2 text-sm">
          <p>
            {x.workflow.name} v{x.version} ·{" "}
            <Badge tone={EX_TONE[x.status] ?? "neutral"}>{x.status}</Badge> · trace{" "}
            {x.correlation_id.slice(0, 8)}
          </p>
          {x.failure_summary ? <FormAlert tone="error">{x.failure_summary}</FormAlert> : null}
          <ol className="flex flex-col gap-1" aria-label="Steps">
            {(x.steps ?? []).map((s) => (
              <li key={s.node_key} className="rounded border border-panel-border p-2">
                <span className="font-semibold">{s.node_key}</span>{" "}
                <span className="text-xs text-panel-muted">{s.node_type}</span>{" "}
                <Badge
                  tone={
                    s.status === "completed" ? "success" : s.status === "failed" ? "danger" : "info"
                  }
                >
                  {s.status}
                </Badge>
                {s.decision ? <span className="ml-1 text-xs">→ {s.decision}</span> : null}
                {s.attempts > 1 ? (
                  <span className="ml-1 text-xs">({s.attempts} attempts)</span>
                ) : null}
                {s.error ? <p className="text-xs text-red-600">{s.error}</p> : null}
                {Object.keys(s.output).length ? (
                  <pre className="mt-1 overflow-x-auto text-[11px]">
                    {JSON.stringify(s.output, null, 1).slice(0, 600)}
                  </pre>
                ) : null}
              </li>
            ))}
          </ol>
          <Input
            label="Reason (for cancel / replay)"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            maxLength={300}
          />
          <div className="flex gap-2">
            {can.cancel &&
            [
              "queued",
              "running",
              "waiting",
              "needs_approval",
              "retrying",
              "needs_attention",
            ].includes(x.status) ? (
              <Button
                size="sm"
                variant="danger"
                disabledReason={reason.trim().length >= 3 ? undefined : "Give a reason."}
                onClick={() => act(wf!.cancel(x.id, reason))}
              >
                Cancel execution
              </Button>
            ) : null}
            {can.replay && ["failed", "dead_letter", "needs_attention"].includes(x.status) ? (
              <Button
                size="sm"
                leadingIcon={<RotateCcw size={14} />}
                disabledReason={reason.trim().length >= 3 ? undefined : "Give a reason."}
                onClick={() => act(wf!.replay(x.id, reason))}
              >
                Replay failed step
              </Button>
            ) : null}
          </div>
          {err ? <FormAlert tone="error">{err}</FormAlert> : null}
        </div>
      )}
    </Dialog>
  );
}

function Approvals() {
  const { tid, wf } = useWorkflows();
  const [status, setStatus] = useState("pending");
  const res = useStableResource<{ items: WfApproval[] }>(
    tid ? `wf-approvals:${tid}:${status}` : null,
    (signal) => wf!.approvals(status, { signal }),
  );
  const [reason, setReason] = useState("");
  const [err, setErr] = useState<string | null>(null);
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-end gap-2">
        <div className="max-w-48">
          <Select
            label="Status"
            value={status}
            onChange={(e) => setStatus(e.target.value)}
            options={["pending", "approved", "rejected", "expired"].map((s) => ({
              value: s,
              label: s,
            }))}
          />
        </div>
        <div className="min-w-64 flex-1">
          <Input
            label="Reason (required to reject)"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            maxLength={500}
          />
        </div>
      </div>
      {err ? <FormAlert tone="error">{err}</FormAlert> : null}
      {(res.data?.items ?? []).length === 0 ? (
        <p className="text-sm text-panel-muted">{res.data ? "Nothing here." : "Loading…"}</p>
      ) : null}
      <ul className="flex flex-col gap-2">
        {(res.data?.items ?? []).map((a) => (
          <li key={a.id} className="rounded border border-panel-border p-3 text-sm">
            <p className="font-semibold">{a.title}</p>
            <p className="text-xs text-panel-muted">
              {a.workflow} · {a.approver} · expires {new Date(a.expires_at).toLocaleString()}
              {a.decided_by ? ` · ${a.status} by ${a.decided_by}` : ""}
              {a.reason ? ` — ${a.reason}` : ""}
            </p>
            {a.details ? <p className="mt-1">{a.details}</p> : null}
            {a.can_decide ? (
              <div className="mt-2 flex gap-2">
                <Button
                  size="sm"
                  variant="success"
                  leadingIcon={<Check size={14} />}
                  onClick={() =>
                    wf!
                      .decide(a.id, true, reason || null)
                      .then(res.reload)
                      .catch((e: unknown) => setErr(describeError(e)))
                  }
                >
                  Approve
                </Button>
                <Button
                  size="sm"
                  variant="danger"
                  leadingIcon={<X size={14} />}
                  disabledReason={reason.trim() ? undefined : "Give a reason to reject."}
                  onClick={() =>
                    wf!
                      .decide(a.id, false, reason)
                      .then(res.reload)
                      .catch((e: unknown) => setErr(describeError(e)))
                  }
                >
                  Reject
                </Button>
              </div>
            ) : null}
          </li>
        ))}
      </ul>
    </div>
  );
}

function Endpoints() {
  const { tid, wf, can } = useWorkflows();
  const res = useStableResource<{
    items: { id: string; name: string; url: string; enabled: boolean; signed: boolean }[];
  }>(tid ? `wf-eps:${tid}` : null, (signal) => wf!.endpoints({ signal }));
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [secret, setSecret] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm text-panel-muted">
        Workflows can only send data to endpoints registered here (https only; private and internal
        addresses are blocked). Each request is signed with X-KVL-Signature.
      </p>
      <ul className="flex flex-col gap-1 text-sm">
        {(res.data?.items ?? []).map((e) => (
          <li key={e.id} className="flex items-center gap-2">
            <span className="font-semibold">{e.name}</span>{" "}
            <span className="text-xs text-panel-muted">{e.url}</span>
            {can.secrets ? (
              <Button
                size="sm"
                variant="ghost"
                aria-label={`Delete ${e.name}`}
                leadingIcon={<Trash2 size={14} />}
                onClick={() => wf!.deleteEndpoint(e.id).then(res.reload)}
              />
            ) : null}
          </li>
        ))}
      </ul>
      {can.secrets ? (
        <form
          className="grid gap-2 sm:grid-cols-[1fr_2fr_auto] sm:items-end"
          onSubmit={(e) => {
            e.preventDefault();
            setErr(null);
            wf!
              .createEndpoint(name, url)
              .then((r) => {
                setSecret(r.signing_secret);
                setName("");
                setUrl("");
                res.reload();
              })
              .catch((x: unknown) => setErr(describeError(x)));
          }}
        >
          <Input
            label="Endpoint name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={80}
          />
          <Input
            label="HTTPS URL"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            maxLength={500}
          />
          <Button
            type="submit"
            disabledReason={name && url ? undefined : "Name and URL are required."}
          >
            Register
          </Button>
        </form>
      ) : null}
      {secret ? (
        <FormAlert tone="success">
          Signing secret (shown once): <code className="break-all">{secret}</code>{" "}
          <Button
            size="sm"
            variant="ghost"
            leadingIcon={<Copy size={12} />}
            onClick={() => void navigator.clipboard?.writeText(secret)}
          >
            Copy
          </Button>
        </FormAlert>
      ) : null}
      {err ? <FormAlert tone="error">{err}</FormAlert> : null}
    </div>
  );
}

function Inbox() {
  const { tid, wf } = useWorkflows();
  const res = useStableResource<Notifications>(tid ? `notes:${tid}` : null, (signal) =>
    wf!.notifications({ signal }),
  );
  if (!res.data) return <Skeleton className="h-24" />;
  return (
    <Panel
      title={`Notifications (${res.data.unread} unread)`}
      actions={
        res.data.unread ? (
          <Button size="sm" variant="secondary" onClick={() => wf!.markRead(null).then(res.reload)}>
            Mark all read
          </Button>
        ) : null
      }
    >
      {res.data.items.length === 0 ? (
        <p className="text-sm text-panel-muted">No notifications.</p>
      ) : null}
      <ul className="flex flex-col gap-1 text-sm">
        {res.data.items.map((n) => (
          <li key={n.id} className={n.read_at ? "text-panel-muted" : "font-semibold"}>
            {n.link ? (
              <Link className="underline" href={n.link}>
                {n.title}
              </Link>
            ) : (
              n.title
            )}
            {n.body ? <span className="ml-1 font-normal">— {n.body}</span> : null}
            <span className="ml-1 text-xs font-normal text-panel-muted">
              {new Date(n.created_at).toLocaleString()}
            </span>
          </li>
        ))}
      </ul>
    </Panel>
  );
}
