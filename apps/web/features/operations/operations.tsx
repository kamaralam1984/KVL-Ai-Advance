"use client";

import { useMemo, useState } from "react";

import { Device } from "@/components/device/device";
import {
  IndicatorLamp,
  KeySwitch,
  SevenSegment,
  TowerLight,
} from "@/components/device/peripherals";
import {
  Badge,
  Button,
  EmptyState,
  ErrorState,
  Input,
  Select,
  Skeleton,
  TableShell,
  Tabs,
  type TabItem,
} from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import { useAuth } from "@/features/auth/auth-provider";
import { useCcResource as useStableResource } from "@/features/call-center/use-call-center";
import { api } from "@/lib/api/client";
import type {
  OpsAuditEvent,
  OpsBackups,
  OpsCheck,
  OpsChecklistItem,
  OpsFinding,
  OpsHealth,
  OpsIncident,
  OpsRelease,
} from "@/lib/api/contracts";

const STATUS_LABEL: Record<string, string> = {
  passed: "Passed",
  failed: "Failed",
  needs_review: "Needs review",
  not_tested: "Not tested",
  risk_accepted: "Risk accepted",
};
const STATUS_TONE: Record<string, "success" | "danger" | "warning" | "neutral" | "info"> = {
  passed: "success",
  failed: "danger",
  needs_review: "warning",
  not_tested: "neutral",
  risk_accepted: "info",
};
const LAMP: Record<string, "green" | "red" | "amber" | "white" | "blue"> = {
  passed: "green",
  failed: "red",
  needs_review: "amber",
  not_tested: "white",
  risk_accepted: "blue",
};
const SEV_TONE: Record<string, "danger" | "warning" | "info" | "neutral"> = {
  critical: "danger",
  high: "danger",
  medium: "warning",
  low: "neutral",
  sev1: "danger",
  sev2: "danger",
  sev3: "warning",
  sev4: "neutral",
};
const when = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleString() : "—");
const label = (s: string) => s.replaceAll("_", " ");

function useOps() {
  const { can } = useAuth();
  const ops = useMemo(() => api.ops(), []);
  return {
    ops,
    can: {
      read: can("operations.read"),
      manage: can("operations.manage"),
      security: can("security.manage"),
      approve: can("release.approve"),
      audit: can("security.events.read"),
      sessions: can("security.sessions.manage"),
    },
  };
}

function useAction(reload: () => void) {
  const [msg, setMsg] = useState<{ tone: "error" | "success"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setBusy(true);
    setMsg(null);
    try {
      await fn();
      setMsg({ tone: "success", text: ok });
      reload();
    } catch (e) {
      setMsg({ tone: "error", text: describeError(e) });
    } finally {
      setBusy(false);
    }
  };
  const alert = msg ? <FormAlert tone={msg.tone}>{msg.text}</FormAlert> : null;
  return { run, busy, alert };
}

export function OperationsConsole() {
  const { can } = useOps();
  const [tab, setTab] = useState("health");
  if (!can.read)
    return (
      <EmptyState
        title="No access to the operations console"
        description="It is for platform staff with the operations.read permission."
      />
    );
  const items: TabItem[] = [
    { id: "health", label: "Health", content: <Health /> },
    { id: "findings", label: "Findings", content: <Findings /> },
    { id: "incidents", label: "Incidents", content: <Incidents /> },
    { id: "backups", label: "Backups & restore", content: <Backups /> },
    { id: "releases", label: "Releases", content: <Releases /> },
    { id: "checklist", label: "Launch checklist", content: <Checklist /> },
    ...(can.audit ? [{ id: "audit", label: "Audit", content: <Audit /> }] : []),
  ];
  return (
    <Tabs
      label="Operations"
      surface="shell"
      value={tab}
      onValueChange={setTab}
      items={items.map((it) => ({
        ...it,
        content: (
          <div className="kvl-plate rounded-[var(--radius-lg)] border border-panel-border bg-panel-surface p-3 text-panel-text sm:p-4">
            {it.content}
          </div>
        ),
      }))}
    />
  );
}

function CheckRow({ c }: { c: OpsCheck }) {
  return (
    <li className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--dev-border)] py-2 text-xs">
      <span className="flex min-w-0 items-center gap-3">
        <IndicatorLamp
          color={LAMP[c.status] ?? "white"}
          on
          label={c.label}
          size={11}
          blink={c.status === "failed"}
        />
        <span className="text-[var(--dev-muted)]">{c.detail}</span>
      </span>
      <span className="font-mono text-[var(--dev-text)]">
        {STATUS_LABEL[c.status]} · {c.owner}
      </span>
    </li>
  );
}

function Health() {
  const { ops } = useOps();
  const res = useStableResource<OpsHealth>("ops-health", (signal) => ops.health({ signal }));
  if (res.error) return <ErrorState title="Couldn't load health" description={res.error} />;
  const h = res.data;
  if (!h) return <Skeleton className="h-64" />;
  const m = h.metrics;
  return (
    <div className="flex flex-col gap-4">
      <Device
        title="Platform health"
        subtitle={`Checked ${when(h.checked_at)} · every light is a measured result`}
        status={
          <TowerLight
            label={STATUS_LABEL[h.overall] ?? h.overall}
            red={h.overall === "failed"}
            amber={h.overall === "needs_review" || h.overall === "not_tested"}
            green={h.overall === "passed"}
          />
        }
      >
        <div className="flex flex-wrap gap-5">
          <SevenSegment label="Active workspaces" value={m.tenants_active ?? 0} digits={4} />
          <SevenSegment label="Calls 24 h" value={m.calls_24h ?? 0} digits={5} />
          <SevenSegment
            label="Failed calls 24 h"
            value={m.calls_failed_24h ?? 0}
            digits={4}
            color="#f87171"
          />
          <SevenSegment label="AI jobs queued" value={m.intelligence_queued ?? 0} digits={4} />
          <SevenSegment
            label="Dead letters"
            value={(m.workflow_dead_letter ?? 0) + (m.billing_events_failed ?? 0)}
            digits={4}
            color="#fbbf24"
          />
          <SevenSegment
            label="MFA staff"
            value={`${h.mfa.with_mfa}-${h.mfa.platform_users}`}
            digits={5}
          />
        </div>
        <ul className="mt-4">
          {h.checks.map((c) => (
            <CheckRow key={c.key} c={c} />
          ))}
        </ul>
      </Device>
      <Button variant="secondary" onClick={res.reload}>
        Re-run checks
      </Button>
    </div>
  );
}

function Findings() {
  const { ops, can } = useOps();
  const res = useStableResource<OpsFinding[]>("ops-findings", (signal) => ops.findings({ signal }));
  const { run, busy, alert } = useAction(res.reload);
  const [sel, setSel] = useState<string | null>(null);
  const [form, setForm] = useState({
    status: "in_progress",
    evidence: "",
    reason: "",
    expires: "",
    controls: "",
  });
  if (res.error) return <ErrorState title="Couldn't load findings" description={res.error} />;
  if (!res.data) return <Skeleton className="h-48" />;
  const f = res.data.find((x) => x.id === sel);
  const open = res.data.filter((x) => ["open", "in_progress"].includes(x.status));
  return (
    <div className="flex flex-col gap-4">
      {alert}
      <div className="flex flex-wrap gap-4">
        {(["critical", "high", "medium", "low"] as const).map((s) => (
          <SevenSegment
            key={s}
            label={`Open ${s}`}
            value={open.filter((x) => x.severity === s).length}
            digits={2}
            color={s === "critical" || s === "high" ? "#f87171" : undefined}
          />
        ))}
      </div>
      <TableShell
        caption="Security findings"
        columns={[
          { key: "t", header: "Finding" },
          { key: "s", header: "Severity", width: "w-24" },
          { key: "st", header: "Status", width: "w-32" },
          { key: "o", header: "Owner", width: "w-40" },
          { key: "a", header: "", width: "w-20" },
        ]}
      >
        {res.data.map((x) => (
          <tr key={x.id} className="border-b border-panel-border align-top">
            <td className="py-2">
              <span className="font-medium">{x.title}</span>
              <span className="block text-xs text-panel-muted">{x.description}</span>
            </td>
            <td className="py-2">
              <Badge tone={SEV_TONE[x.severity] ?? "neutral"}>{x.severity}</Badge>
            </td>
            <td className="py-2 text-xs">{label(x.status)}</td>
            <td className="py-2 text-xs">{x.owner ?? "—"}</td>
            <td className="py-2 text-right">
              <Button size="sm" variant="ghost" onClick={() => setSel(x.id)}>
                Open
              </Button>
            </td>
          </tr>
        ))}
      </TableShell>
      {f ? (
        <Device title={f.title} subtitle={`${f.area} · ${f.severity} · ${label(f.status)}`}>
          <dl className="grid gap-2 text-xs sm:grid-cols-2">
            <div>
              <dt className="text-[var(--dev-muted)]">Mitigation</dt>
              <dd className="whitespace-pre-wrap">{f.mitigation ?? "—"}</dd>
            </div>
            <div>
              <dt className="text-[var(--dev-muted)]">Evidence</dt>
              <dd className="whitespace-pre-wrap">{f.evidence ?? "—"}</dd>
            </div>
          </dl>
          {can.security ? (
            <div className="mt-4 grid gap-3 rounded-md bg-[var(--dev-face)] sm:grid-cols-2">
              <div className="kvl-plate rounded-md bg-panel-surface p-3 text-panel-text sm:col-span-2">
                <div className="grid gap-3 sm:grid-cols-2">
                  <Select
                    label="Status"
                    value={form.status}
                    onChange={(e) => setForm({ ...form, status: e.target.value })}
                    options={[
                      "open",
                      "in_progress",
                      "fixed",
                      "risk_accepted",
                      "false_positive",
                    ].map((v) => ({ value: v, label: label(v) }))}
                  />
                  <Input
                    label="Evidence (test, commit, report)"
                    value={form.evidence}
                    onChange={(e) => setForm({ ...form, evidence: e.target.value })}
                  />
                  {form.status === "risk_accepted" ? (
                    <>
                      <Input
                        label="Acceptance reason"
                        value={form.reason}
                        onChange={(e) => setForm({ ...form, reason: e.target.value })}
                      />
                      <Input
                        label="Acceptance expires"
                        type="date"
                        value={form.expires}
                        onChange={(e) => setForm({ ...form, expires: e.target.value })}
                      />
                      {f.severity === "critical" ? (
                        <Input
                          label="Compensating controls"
                          value={form.controls}
                          onChange={(e) => setForm({ ...form, controls: e.target.value })}
                        />
                      ) : null}
                    </>
                  ) : null}
                </div>
                <Button
                  className="mt-3"
                  disabled={busy}
                  onClick={() =>
                    run(
                      () =>
                        ops.updateFinding(f.id, {
                          status: form.status,
                          ...(form.evidence ? { evidence: form.evidence } : {}),
                          ...(form.status === "risk_accepted"
                            ? {
                                acceptance_reason: form.reason,
                                acceptance_expires_at: form.expires
                                  ? new Date(form.expires).toISOString()
                                  : null,
                                ...(form.controls ? { compensating_controls: form.controls } : {}),
                              }
                            : {}),
                        }),
                      "Finding updated.",
                    )
                  }
                >
                  Save
                </Button>
              </div>
            </div>
          ) : null}
        </Device>
      ) : null}
    </div>
  );
}

const CATEGORIES = [
  "account_takeover",
  "credential_exposed",
  "cross_tenant_exposure",
  "recording_leak",
  "provider_outage",
  "unsafe_ai_output",
  "payment_anomaly",
  "database_loss",
  "infrastructure_compromise",
  "abnormal_calling",
  "other",
];

function Incidents() {
  const { ops, can } = useOps();
  const res = useStableResource<OpsIncident[]>("ops-incidents", (signal) =>
    ops.incidents({ signal }),
  );
  const { run, busy, alert } = useAction(res.reload);
  const [form, setForm] = useState({
    title: "",
    severity: "sev3",
    category: "provider_outage",
    summary: "",
  });
  const [note, setNote] = useState<Record<string, string>>({});
  if (res.error) return <ErrorState title="Couldn't load incidents" description={res.error} />;
  if (!res.data) return <Skeleton className="h-48" />;
  return (
    <div className="flex flex-col gap-4">
      {alert}
      {can.security ? (
        <div className="grid gap-3 sm:grid-cols-4">
          <Input
            label="Title"
            value={form.title}
            onChange={(e) => setForm({ ...form, title: e.target.value })}
          />
          <Select
            label="Severity"
            value={form.severity}
            onChange={(e) => setForm({ ...form, severity: e.target.value })}
            options={["sev1", "sev2", "sev3", "sev4"].map((v) => ({
              value: v,
              label: v.toUpperCase(),
            }))}
          />
          <Select
            label="Runbook"
            value={form.category}
            onChange={(e) => setForm({ ...form, category: e.target.value })}
            options={CATEGORIES.map((v) => ({ value: v, label: label(v) }))}
          />
          <Input
            label="Summary"
            value={form.summary}
            onChange={(e) => setForm({ ...form, summary: e.target.value })}
          />
          <div className="sm:col-span-4">
            <Button
              disabled={busy || form.title.length < 5 || form.summary.length < 10}
              onClick={() => run(() => ops.createIncident(form), "Incident opened.")}
            >
              Open incident
            </Button>
          </div>
        </div>
      ) : null}
      {res.data.length === 0 ? (
        <p className="text-sm text-panel-muted">No incidents recorded.</p>
      ) : null}
      {res.data.map((i) => (
        <Device
          key={i.id}
          title={i.title}
          subtitle={`${i.severity.toUpperCase()} · ${label(i.category)} · ${label(i.status)} · detected ${when(i.detected_at)}`}
          status={
            <IndicatorLamp
              color={i.status === "open" ? "red" : i.status === "mitigated" ? "amber" : "green"}
              on
              label={label(i.status)}
              blink={i.status === "open"}
            />
          }
        >
          <p className="text-xs">{i.summary}</p>
          <ol className="mt-2 flex flex-col gap-0.5 text-[11px] text-[var(--dev-muted)]">
            {i.timeline.map((t, k) => (
              <li key={k}>
                {when(t.at)} — {t.note}
              </li>
            ))}
          </ol>
          {can.security && i.status !== "closed" ? (
            <div className="kvl-plate mt-3 flex flex-wrap items-end gap-3 rounded-md bg-panel-surface p-3 text-panel-text">
              <Input
                label="Timeline note / post-incident review"
                value={note[i.id] ?? ""}
                onChange={(e) => setNote({ ...note, [i.id]: e.target.value })}
              />
              <Button
                size="sm"
                variant="secondary"
                disabled={busy || !note[i.id]}
                onClick={() =>
                  run(() => ops.updateIncident(i.id, { note: note[i.id] }), "Note added.")
                }
              >
                Add note
              </Button>
              {(["mitigated", "resolved", "closed"] as const).map((s) => (
                <Button
                  key={s}
                  size="sm"
                  variant={s === "closed" ? "primary" : "secondary"}
                  disabled={busy}
                  onClick={() =>
                    run(
                      () =>
                        ops.updateIncident(i.id, {
                          status: s,
                          ...(s === "closed" && note[i.id] ? { postmortem: note[i.id] } : {}),
                        }),
                      `Marked ${s}.`,
                    )
                  }
                >
                  {s === "closed" ? "Close (uses note as review)" : `Mark ${s}`}
                </Button>
              ))}
            </div>
          ) : null}
        </Device>
      ))}
    </div>
  );
}

function Backups() {
  const { ops } = useOps();
  const res = useStableResource<OpsBackups>("ops-backups", (signal) => ops.backups({ signal }));
  if (res.error) return <ErrorState title="Couldn't load backups" description={res.error} />;
  const d = res.data;
  if (!d) return <Skeleton className="h-48" />;
  return (
    <div className="flex flex-col gap-4">
      <FormAlert tone="info">
        {d.objectives.note} Backups run from <code>infra/scripts/ops/backup.sh</code>; restore tests
        from <code>restore-test.sh</code>.
      </FormAlert>
      <TableShell
        caption="Backup runs"
        columns={[
          { key: "w", header: "Finished" },
          { key: "s", header: "Status", width: "w-28" },
          { key: "z", header: "Size", width: "w-24" },
          { key: "e", header: "Encrypted", width: "w-24" },
          { key: "h", header: "SHA-256" },
        ]}
        isEmpty={d.runs.length === 0}
        empty="No backups recorded yet."
      >
        {d.runs.map((b) => (
          <tr key={b.id} className="border-b border-panel-border">
            <td className="py-1.5 text-xs">{when(b.finished_at ?? b.started_at)}</td>
            <td className="py-1.5">
              <Badge
                tone={
                  b.status === "succeeded"
                    ? "success"
                    : b.status === "failed"
                      ? "danger"
                      : "neutral"
                }
              >
                {b.status}
              </Badge>
            </td>
            <td className="py-1.5 text-xs">
              {b.size_bytes ? `${(b.size_bytes / 1048576).toFixed(1)} MB` : "—"}
            </td>
            <td className="py-1.5 text-xs">{b.encrypted ? "yes" : "NO"}</td>
            <td className="py-1.5 font-mono text-[11px]">
              {b.sha256 ? `${b.sha256.slice(0, 16)}…` : (b.error ?? "—")}
            </td>
          </tr>
        ))}
      </TableShell>
      <TableShell
        caption="Restore tests"
        columns={[
          { key: "w", header: "When" },
          { key: "s", header: "Result", width: "w-24" },
          { key: "d", header: "Restore time", width: "w-28" },
          { key: "a", header: "Backup age", width: "w-28" },
          { key: "c", header: "Checks" },
        ]}
        isEmpty={d.restore_tests.length === 0}
        empty="No restore test recorded yet."
      >
        {d.restore_tests.map((r) => {
          const rls = r.checks.rls_tables as { restored?: number; live?: number } | undefined;
          return (
            <tr key={r.id} className="border-b border-panel-border">
              <td className="py-1.5 text-xs">{when(r.finished_at)}</td>
              <td className="py-1.5">
                <Badge tone={r.status === "passed" ? "success" : "danger"}>{r.status}</Badge>
              </td>
              <td className="py-1.5 text-xs">{r.duration_s} s</td>
              <td className="py-1.5 text-xs">{r.data_loss_window_s ?? 0} s</td>
              <td className="py-1.5 text-xs">
                RLS {rls?.restored ?? "?"}/{rls?.live ?? "?"} · {r.target}
              </td>
            </tr>
          );
        })}
      </TableShell>
    </div>
  );
}

const ROLES = ["engineering", "security", "product", "operations", "privacy", "executive"];

function Releases() {
  const { ops, can } = useOps();
  const res = useStableResource<OpsRelease[]>("ops-releases", (signal) => ops.releases({ signal }));
  const { run, busy, alert } = useAction(res.reload);
  const [form, setForm] = useState({ version: "", commit_sha: "", environment: "staging" });
  const [role, setRole] = useState("engineering");
  const [noteText, setNoteText] = useState("");
  if (res.error) return <ErrorState title="Couldn't load releases" description={res.error} />;
  if (!res.data) return <Skeleton className="h-48" />;
  return (
    <div className="flex flex-col gap-4">
      {alert}
      {can.manage ? (
        <div className="grid gap-3 sm:grid-cols-4">
          <Input
            label="Version"
            value={form.version}
            onChange={(e) => setForm({ ...form, version: e.target.value })}
          />
          <Input
            label="Commit SHA"
            value={form.commit_sha}
            onChange={(e) => setForm({ ...form, commit_sha: e.target.value })}
          />
          <Select
            label="Environment"
            value={form.environment}
            onChange={(e) => setForm({ ...form, environment: e.target.value })}
            options={[
              { value: "staging", label: "Staging" },
              { value: "production", label: "Production" },
            ]}
          />
          <div className="flex items-end">
            <Button
              disabled={busy || !form.version || form.commit_sha.length < 7}
              onClick={() => run(() => ops.createRelease(form), "Release recorded.")}
            >
              Record release
            </Button>
          </div>
        </div>
      ) : null}
      {res.data.length === 0 ? (
        <p className="text-sm text-panel-muted">No releases recorded.</p>
      ) : null}
      {res.data.map((r) => (
        <Device
          key={r.id}
          title={`${r.version} → ${r.environment}`}
          subtitle={`commit ${r.commit_sha.slice(0, 12)} · schema ${r.migration_head ?? "?"} · ${label(r.status)}`}
          status={
            <TowerLight
              label={r.go ? "Go" : "No-go"}
              green={r.go}
              red={r.approvals.some((a) => a.decision === "rejected")}
              amber={!r.go && !r.approvals.some((a) => a.decision === "rejected")}
            />
          }
        >
          <div className="flex flex-wrap gap-4">
            {ROLES.map((ro) => {
              const a = r.approvals.find((x) => x.role === ro);
              return (
                <IndicatorLamp
                  key={ro}
                  color={!a ? "white" : a.decision === "approved" ? "green" : "red"}
                  on={Boolean(a)}
                  label={ro}
                  size={11}
                />
              );
            })}
          </div>
          {can.approve && r.missing_approvals.length ? (
            <div className="kvl-plate mt-3 flex flex-wrap items-end gap-3 rounded-md bg-panel-surface p-3 text-panel-text">
              <Select
                label="Approving as"
                value={role}
                onChange={(e) => setRole(e.target.value)}
                options={r.missing_approvals.map((v) => ({ value: v, label: v }))}
              />
              <Input
                label="Evidence reviewed / note"
                value={noteText}
                onChange={(e) => setNoteText(e.target.value)}
              />
              <Button
                size="sm"
                variant="success"
                disabled={busy || noteText.length < 5}
                onClick={() =>
                  run(
                    () => ops.approve(r.id, { role, decision: "approved", note: noteText }),
                    `${role} approved.`,
                  )
                }
              >
                Approve
              </Button>
              <Button
                size="sm"
                variant="danger"
                disabled={busy || noteText.length < 5}
                onClick={() =>
                  run(
                    () => ops.approve(r.id, { role, decision: "rejected", note: noteText }),
                    `${role} rejected.`,
                  )
                }
              >
                Reject
              </Button>
            </div>
          ) : null}
          {can.manage && r.status === "planned" ? (
            <div className="mt-3 flex gap-3">
              <Button
                size="sm"
                disabled={busy}
                onClick={() => run(() => ops.releaseStatus(r.id, "deployed"), "Marked deployed.")}
              >
                Mark deployed
              </Button>
            </div>
          ) : null}
        </Device>
      ))}
    </div>
  );
}

function Checklist() {
  const { ops, can } = useOps();
  const res = useStableResource<OpsChecklistItem[]>("ops-checklist", (signal) =>
    ops.checklist({ signal }),
  );
  const { run, busy, alert } = useAction(res.reload);
  const [edit, setEdit] = useState<Record<string, { status: string; evidence: string }>>({});
  if (res.error) return <ErrorState title="Couldn't load the checklist" description={res.error} />;
  if (!res.data) return <Skeleton className="h-48" />;
  const passed = res.data.filter(
    (c) => c.status === "passed" || c.status === "risk_accepted",
  ).length;
  const sections = [...new Set(res.data.map((c) => c.section))];
  return (
    <div className="flex flex-col gap-4">
      {alert}
      <div className="flex flex-wrap items-end gap-4">
        <SevenSegment
          label="Items with evidence"
          value={`${passed}-${res.data.length}`}
          digits={5}
        />
        <p className="max-w-xl text-xs text-panel-muted">
          Launch is an approval decision backed by evidence. An item only counts as passed with
          evidence attached; nothing here turns green by itself.
        </p>
      </div>
      {sections.map((sec) => (
        <Device
          key={sec}
          title={sec}
          subtitle={`${res.data!.filter((c) => c.section === sec && c.status === "passed").length} passed`}
        >
          <ul className="flex flex-col">
            {res
              .data!.filter((c) => c.section === sec)
              .map((c) => {
                const e = edit[c.key] ?? { status: c.status, evidence: c.evidence ?? "" };
                return (
                  <li
                    key={c.key}
                    className="flex flex-wrap items-center gap-3 border-b border-[var(--dev-border)] py-2 text-xs"
                  >
                    <IndicatorLamp color={LAMP[c.status] ?? "white"} on label={c.label} size={10} />
                    <Badge tone={STATUS_TONE[c.status] ?? "neutral"} surface="shell">
                      {STATUS_LABEL[c.status] ?? c.status}
                    </Badge>
                    {c.evidence ? (
                      <span className="text-[var(--dev-muted)]">{c.evidence}</span>
                    ) : null}
                    {can.manage ? (
                      <span className="kvl-plate ml-auto flex flex-wrap items-end gap-2 rounded bg-panel-surface p-2 text-panel-text">
                        <Select
                          label="Status"
                          hideLabel
                          value={e.status}
                          onChange={(ev) =>
                            setEdit({ ...edit, [c.key]: { ...e, status: ev.target.value } })
                          }
                          options={Object.keys(STATUS_LABEL).map((v) => ({
                            value: v,
                            label: STATUS_LABEL[v]!,
                          }))}
                        />
                        <Input
                          label="Evidence"
                          hideLabel
                          placeholder="Evidence link / note"
                          value={e.evidence}
                          onChange={(ev) =>
                            setEdit({ ...edit, [c.key]: { ...e, evidence: ev.target.value } })
                          }
                        />
                        <Button
                          size="sm"
                          variant="secondary"
                          disabled={busy}
                          onClick={() =>
                            run(
                              () => ops.updateChecklist(c.key, e.status, e.evidence || null),
                              "Checklist updated.",
                            )
                          }
                        >
                          Save
                        </Button>
                      </span>
                    ) : null}
                  </li>
                );
              })}
          </ul>
        </Device>
      ))}
    </div>
  );
}

function Audit() {
  const { ops, can } = useOps();
  const [q, setQ] = useState({ event_type: "", outcome: "", email: "", days: "7" });
  const [applied, setApplied] = useState(q);
  const query = useMemo(() => {
    const p = new URLSearchParams();
    for (const [k, v] of Object.entries(applied)) if (v) p.set(k, v);
    return `?${p.toString()}`;
  }, [applied]);
  const res = useStableResource<OpsAuditEvent[]>(`ops-audit:${query}`, (signal) =>
    ops.audit(query, { signal }),
  );
  const { run, busy, alert } = useAction(res.reload);
  const [tenantId, setTenantId] = useState("");
  const [reason, setReason] = useState("");
  const [armed, setArmed] = useState(false);
  return (
    <div className="flex flex-col gap-4">
      {alert}
      <div className="grid gap-3 sm:grid-cols-5">
        <Input
          label="Event type"
          placeholder="e.g. login"
          value={q.event_type}
          onChange={(e) => setQ({ ...q, event_type: e.target.value })}
        />
        <Select
          label="Outcome"
          value={q.outcome}
          onChange={(e) => setQ({ ...q, outcome: e.target.value })}
          options={[
            { value: "", label: "Any" },
            { value: "success", label: "Success" },
            { value: "failure", label: "Failure" },
          ]}
        />
        <Input
          label="User email"
          value={q.email}
          onChange={(e) => setQ({ ...q, email: e.target.value })}
        />
        <Select
          label="Period"
          value={q.days}
          onChange={(e) => setQ({ ...q, days: e.target.value })}
          options={["1", "7", "30", "90"].map((d) => ({ value: d, label: `${d} days` }))}
        />
        <div className="flex items-end">
          <Button onClick={() => setApplied(q)}>Search</Button>
        </div>
      </div>
      {res.error ? <ErrorState title="Couldn't search" description={res.error} /> : null}
      <TableShell
        caption="Audit events"
        columns={[
          { key: "w", header: "When", width: "w-44" },
          { key: "e", header: "Event" },
          { key: "o", header: "Outcome", width: "w-24" },
          { key: "u", header: "User" },
          { key: "d", header: "Details" },
        ]}
        isEmpty={(res.data ?? []).length === 0}
        empty="No matching events."
      >
        {(res.data ?? []).map((e) => (
          <tr key={e.id} className="border-b border-panel-border align-top">
            <td className="py-1.5 text-xs">{when(e.at)}</td>
            <td className="py-1.5 text-xs">{e.event_type}</td>
            <td className="py-1.5">
              <Badge tone={e.outcome === "success" ? "success" : "danger"}>{e.outcome}</Badge>
            </td>
            <td className="py-1.5 text-xs">{e.user ?? "—"}</td>
            <td className="py-1.5 font-mono text-[11px] break-all">{JSON.stringify(e.details)}</td>
          </tr>
        ))}
      </TableShell>
      {can.sessions ? (
        <Device
          title="Incident response: sign a workspace out"
          subtitle="Revokes every session of the workspace's members (yours excluded). Audited."
        >
          <div className="kvl-plate flex flex-wrap items-end gap-3 rounded-md bg-panel-surface p-3 text-panel-text">
            <Input
              label="Workspace ID"
              value={tenantId}
              onChange={(e) => setTenantId(e.target.value)}
            />
            <Input label="Reason" value={reason} onChange={(e) => setReason(e.target.value)} />
            <KeySwitch label="Arm revoke" armed={armed} onArmedChange={setArmed} />
            <Button
              variant="danger"
              disabled={!armed || busy || reason.length < 5 || tenantId.length < 30}
              onClick={() =>
                run(async () => {
                  const out = await ops.revokeTenantSessions(tenantId.trim(), reason);
                  setArmed(false);
                  return out;
                }, "Sessions revoked.")
              }
            >
              Revoke sessions
            </Button>
          </div>
        </Device>
      ) : null}
    </div>
  );
}
