"use client";

import {
  CircleAlert,
  OctagonX,
  Pause,
  Play,
  PlayCircle,
  RefreshCw,
  ScanSearch,
  Square,
  Waves,
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";

import { Device, DeviceWell, Lamp, LedMeter, Readout } from "@/components/device/device";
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
import { useAuth } from "@/features/auth/auth-provider";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import { useResource } from "@/features/crm/use-resource";
import { relativeTime } from "@/features/dashboard/format";
import { api } from "@/lib/api/client";
import type { ExecCheck, ExecConsole, ExecPreview, ExecRoute, ExecRun } from "@/lib/api/contracts";

export const POLL_MS = 3000;
/** Data older than this is shown as stale, never as live. */
export const STALE_MS = 10_000;
const LIVE = [
  "starting",
  "running",
  "pausing",
  "paused",
  "draining",
  "stopping",
  "needs_attention",
];

export const RUN_TONE: Record<string, "neutral" | "success" | "warning" | "danger" | "info"> = {
  starting: "info",
  running: "success",
  pausing: "warning",
  paused: "warning",
  draining: "info",
  stopping: "warning",
  needs_attention: "danger",
  completed: "neutral",
  cancelled: "neutral",
  failed: "danger",
};
const RUN_TEXT: Record<string, string> = {
  starting: "Starting — the worker is picking the run up",
  running: "Running — dispatching eligible contacts",
  pausing: "Pausing — no new calls; active calls are finishing",
  paused: "Paused — no new calls are placed",
  draining: "Draining — no new calls; queued contacts will expire",
  stopping: "Stopping — cancelling; active calls are being handled",
  needs_attention: "Needs attention — dispatch stopped until an operator resumes",
  completed: "Completed",
  cancelled: "Cancelled",
  failed: "Failed",
};

export function useExecution() {
  const { tenant, canTenant } = useAuth();
  const tid = tenant?.id ?? null;
  const ex = useMemo(() => (tid ? api.execution(tid) : null), [tid]);
  return {
    tid,
    ex,
    can: {
      view: canTenant("campaigns.execution.view"),
      execute: canTenant("campaigns.execute"),
      stop: canTenant("campaigns.emergency_stop"),
      limits: canTenant("campaigns.execution.limits"),
    },
  };
}

function fmtDuration(s: number): string {
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m ${s % 60}s`;
  return `${Math.floor(m / 60)}h ${m % 60}m`;
}

function checkTone(s: ExecCheck["status"]): "success" | "warning" | "danger" | "neutral" {
  return s === "ok"
    ? "success"
    : s === "warning"
      ? "warning"
      : s === "blocked"
        ? "danger"
        : "neutral";
}

export function CheckList({ checks }: { checks: ExecCheck[] }) {
  return (
    <ul className="flex flex-col gap-1.5" aria-label="Execution checks">
      {checks.map((c) => (
        <li key={c.key} className="flex items-start gap-2 text-sm">
          <Badge tone={checkTone(c.status)}>{c.status}</Badge>
          <span>{c.message}</span>
        </li>
      ))}
    </ul>
  );
}

/** Polls the console every 3 s; tracks freshness so stale data is never shown as live. */
function useConsole(campaignId: string) {
  const { tid, ex } = useExecution();
  const { handleAuthError } = useAuth();
  const [data, setData] = useState<ExecConsole | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [okAt, setOkAt] = useState<number | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const [tick, setTick] = useState(0);
  const reload = useCallback(() => setTick((t) => t + 1), []);

  useEffect(() => {
    if (!ex || !tid) return;
    const c = new AbortController();
    ex.console(campaignId, { signal: c.signal })
      .then((d) => {
        if (c.signal.aborted) return;
        setData(d);
        setError(null);
        setOkAt(Date.now());
      })
      .catch((err: unknown) => {
        if (c.signal.aborted || handleAuthError(err)) return;
        setError(describeError(err));
      });
    return () => c.abort();
  }, [ex, tid, campaignId, tick, handleAuthError]);

  useEffect(() => {
    const id = setInterval(() => {
      setNow(Date.now());
      if (document.visibilityState === "visible") setTick((t) => t + 1);
    }, POLL_MS);
    return () => clearInterval(id);
  }, []);
  const stale = okAt === null || now - okAt > STALE_MS;
  return { data, error, okAt, stale, reload };
}

export function ExecutionConsole({ campaignId }: { campaignId: string }) {
  const { can } = useExecution();
  const { data, error, okAt, stale, reload } = useConsole(campaignId);
  if (!can.view)
    return (
      <EmptyState
        title="Campaign execution isn't available for your role"
        description="Ask a workspace admin for the campaign execution view permission."
      />
    );
  if (!data && error) return <ErrorState description={error} onRetry={reload} />;
  if (!data) return <Skeleton className="h-96" />;
  const run = data.run;
  const live = run ? LIVE.includes(run.status) : false;
  return (
    <div className="flex flex-col gap-4">
      <Freshness okAt={okAt} stale={stale} error={error} live={live} />
      {data.limits.emergency_stop ? (
        <FormAlert tone="error">
          Workspace emergency stop is active
          {data.limits.emergency_reason ? `: ${data.limits.emergency_reason}` : ""}. No calls are
          placed in this workspace until an admin clears it.
        </FormAlert>
      ) : null}
      {data.limits.platform.stopped || !data.limits.platform.enabled ? (
        <FormAlert tone="error">
          Auto dialing is stopped on this platform by the operator.
        </FormAlert>
      ) : null}
      {run && live ? (
        <RunView data={data} run={run} campaignId={campaignId} onChanged={reload} stale={stale} />
      ) : (
        <>
          {run ? (
            <RunView
              data={data}
              run={run}
              campaignId={campaignId}
              onChanged={reload}
              stale={stale}
            />
          ) : null}
          <StartPanel data={data} campaignId={campaignId} onStarted={reload} />
        </>
      )}
      <Panel title="Runs">
        {data.runs.length === 0 ? (
          <p className="text-sm text-panel-muted">This campaign has not been executed yet.</p>
        ) : (
          <ul className="flex flex-col gap-1 text-sm" aria-label="Execution runs">
            {data.runs.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center gap-2">
                <Badge tone={RUN_TONE[r.status] ?? "neutral"}>{r.status.replace(/_/g, " ")}</Badge>
                <span>{r.mode}</span>
                <span className="text-panel-muted">
                  {r.started_at ? `started ${relativeTime(r.started_at)}` : "not started"}
                  {r.ended_at ? ` · ended ${relativeTime(r.ended_at)}` : ""}
                </span>
              </li>
            ))}
          </ul>
        )}
      </Panel>
    </div>
  );
}

function Freshness({
  okAt,
  stale,
  error,
  live,
}: {
  okAt: number | null;
  stale: boolean;
  error: string | null;
  live: boolean;
}) {
  return (
    <div
      className="flex flex-wrap items-center gap-3 rounded-[var(--radius-md)] border border-panel-border bg-panel-surface px-3 py-2 text-xs text-panel-muted"
      role="status"
      aria-live="polite"
    >
      <Badge tone={stale ? "warning" : live ? "success" : "neutral"}>
        {stale ? "Stale — not live" : live ? "Live" : "Up to date"}
      </Badge>
      <span>
        {okAt
          ? `Last updated ${new Date(okAt).toLocaleTimeString()} · refreshes every ${POLL_MS / 1000} s`
          : "Not loaded yet"}
      </span>
      {error ? <span className="text-danger-ink">Refresh failed: {error}</span> : null}
    </div>
  );
}

// ------------------------------------------------------------------ start (preview → confirm)

function StartPanel({
  data,
  campaignId,
  onStarted,
}: {
  data: ExecConsole;
  campaignId: string;
  onStarted: () => void;
}) {
  const { tid, ex, can } = useExecution();
  const routes = useResource(
    tid ? `${tid}:exec-providers` : null,
    useCallback((s: AbortSignal) => ex!.providers({ signal: s }), [ex]),
  );
  const [providerId, setProviderId] = useState("");
  const [numberId, setNumberId] = useState("");
  const [mode, setMode] = useState("sequential");
  const cap = Math.min(data.limits.max_concurrent_calls, data.limits.provider_max_concurrency);
  const [concurrency, setConcurrency] = useState(1);
  const [hours, setHours] = useState(8);
  const [preview, setPreview] = useState<ExecPreview | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [understood, setUnderstood] = useState(false);
  const [ackWarnings, setAckWarnings] = useState(false);
  const [idem] = useState(() => `run-${crypto.randomUUID()}`);

  const items: ExecRoute[] = routes.data?.items ?? [];
  const route = items.find((r) => r.id === providerId) ?? null;
  const numbers = route?.numbers ?? [];
  const effConcurrency = mode === "sequential" ? 1 : Math.min(concurrency, cap);
  const startable = ["approved", "scheduled"].includes(data.campaign.status);
  const warnings = preview?.checks.filter((c) => c.status === "warning") ?? [];

  async function runPreview() {
    setBusy("preview");
    setErr(null);
    try {
      setPreview(
        await ex!.preview(campaignId, {
          provider_id: providerId || null,
          from_number_id: numberId || null,
          mode,
          max_concurrency: effConcurrency,
        }),
      );
    } catch (e) {
      setErr(describeError(e));
    } finally {
      setBusy(null);
    }
  }

  async function start() {
    setBusy("start");
    setErr(null);
    try {
      await ex!.start(campaignId, {
        provider_id: providerId,
        from_number_id: numberId,
        mode,
        max_concurrency: effConcurrency,
        max_duration_hours: hours,
        idempotency_key: idem,
        confirm: true,
        acknowledge_warnings: ackWarnings,
      });
      setConfirmOpen(false);
      onStarted();
    } catch (e) {
      setErr(describeError(e));
    } finally {
      setBusy(null);
    }
  }

  return (
    <Panel title="Start execution" icon={<PlayCircle size={16} />}>
      {!startable ? (
        <p className="mb-3 text-sm text-panel-muted">
          Only approved campaigns can be executed (this one is{" "}
          {data.campaign.status.replace(/_/g, " ")}).{" "}
          <Link className="underline" href={`/campaigns/${campaignId}`}>
            Open the campaign
          </Link>
        </p>
      ) : null}
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="flex flex-col gap-3">
          <Select
            label="1 · Provider route"
            value={providerId}
            onChange={(e) => {
              setProviderId(e.target.value);
              setNumberId("");
              setPreview(null);
            }}
            options={[
              {
                value: "",
                label: items.length ? "Choose a provider" : "No telephony provider configured",
              },
              ...items.map((r) => ({
                value: r.id,
                label: `${r.name} · ${r.environment}${r.usable ? "" : " (not usable)"}`,
              })),
            ]}
            hint={
              route?.problems.join(" ") ||
              "Configured on the Telephony page; credentials stay on the server."
            }
          />
          <Select
            label="2 · Caller number"
            value={numberId}
            disabled={!route}
            onChange={(e) => {
              setNumberId(e.target.value);
              setPreview(null);
            }}
            options={[
              { value: "", label: route ? "Choose a caller number" : "Choose a provider first" },
              ...numbers.map((n) => ({
                value: n.id,
                label: `${n.number ?? "—"}${n.label ? ` · ${n.label}` : ""}`,
              })),
            ]}
          />
          <Select
            label="3 · Execution mode"
            value={mode}
            onChange={(e) => {
              setMode(e.target.value);
              setPreview(null);
            }}
            options={Object.entries(
              routes.data?.modes ?? {
                sequential: "Controlled sequential",
                parallel: "Limited parallel",
                sandbox: "Test sandbox",
              },
            ).map(([k, v]) => ({ value: k, label: v }))}
            hint="No predictive dialing: every call has a free slot and an AI agent before it is placed."
          />
        </div>
        <Device
          title="Execution limits"
          subtitle="Real bounds: workspace and provider limits cap the dial"
        >
          <div className="flex flex-wrap justify-center gap-6">
            <Knob
              label="Concurrent calls"
              value={effConcurrency}
              min={1}
              max={Math.max(1, cap)}
              step={1}
              defaultValue={1}
              disabled={mode === "sequential" || cap <= 1}
              onChange={(v) => {
                setConcurrency(v);
                setPreview(null);
              }}
              minLabel="1"
              maxLabel={String(cap)}
              hint={
                mode === "sequential"
                  ? "Sequential mode places one call at a time."
                  : `At most ${cap}: workspace ${data.limits.max_concurrent_calls}, provider ${data.limits.provider_max_concurrency}.`
              }
            />
            <Knob
              label="Max duration"
              value={hours}
              min={1}
              max={72}
              step={1}
              defaultValue={8}
              format={(v) => `${v} h`}
              onChange={setHours}
              minLabel="1h"
              maxLabel="72h"
              hint="After this the run drains: queued contacts expire, active calls finish."
            />
          </div>
          <div className="mt-3 grid grid-cols-2 gap-2">
            <Readout label="Dispatch / min" value={String(data.limits.dispatch_per_minute)} />
            <Readout label="Platform cap" value={String(data.limits.platform.max_concurrency)} />
          </div>
        </Device>
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button
          variant="secondary"
          leadingIcon={<ScanSearch size={14} />}
          loading={busy === "preview"}
          onClick={runPreview}
          disabledReason={can.view ? undefined : "Needs the campaign execution view permission."}
        >
          4 · Dry run (no calls)
        </Button>
        <Button
          leadingIcon={<Play size={14} />}
          onClick={() => {
            setUnderstood(false);
            setAckWarnings(false);
            setConfirmOpen(true);
          }}
          disabledReason={
            !can.execute
              ? "Needs the campaigns execute permission."
              : !startable
                ? "The campaign must be approved."
                : !preview
                  ? "Run the dry run first."
                  : preview.blocked
                    ? "Fix the blocked checks first."
                    : !providerId || !numberId
                      ? "Choose a provider and caller number."
                      : undefined
          }
        >
          5 · Start…
        </Button>
      </div>
      {err ? (
        <div className="mt-3">
          <FormAlert tone="error">{err}</FormAlert>
        </div>
      ) : null}
      {preview ? <PreviewResult p={preview} /> : null}
      <Dialog
        open={confirmOpen}
        onClose={() => setConfirmOpen(false)}
        title="Start placing real calls?"
        description={`${preview?.audience?.eligible_now ?? 0} contact(s) are eligible right now. Each is re-checked (consent, do-not-contact, contact hours) immediately before every call.`}
      >
        <div className="flex flex-col gap-3">
          <ul className="list-disc pl-5 text-sm">
            <li>
              Mode: {mode} · up to {effConcurrency} call(s) at once · stops after {hours} h
            </li>
            <li>
              Route: {route?.name} ({route?.environment}) · caller{" "}
              {numbers.find((n) => n.id === numberId)?.number}
            </li>
            <li>
              Agent: {preview?.agent?.name} v{preview?.agent?.version} · voice{" "}
              {preview?.agent?.voice}
            </li>
          </ul>
          {warnings.length ? (
            <>
              <CheckList checks={warnings} />
              <Checkbox
                label="I reviewed these warnings"
                checked={ackWarnings}
                onChange={(e) => setAckWarnings(e.target.checked)}
              />
            </>
          ) : null}
          <Checkbox
            label="I understand this places real phone calls to these contacts"
            checked={understood}
            onChange={(e) => setUnderstood(e.target.checked)}
          />
          {err ? <FormAlert tone="error">{err}</FormAlert> : null}
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setConfirmOpen(false)}>
              Back
            </Button>
            <Button
              loading={busy === "start"}
              onClick={start}
              disabledReason={
                !understood
                  ? "Confirm that you understand."
                  : warnings.length && !ackWarnings
                    ? "Acknowledge the warnings."
                    : undefined
              }
            >
              Start execution
            </Button>
          </div>
        </div>
      </Dialog>
    </Panel>
  );
}

function PreviewResult({ p }: { p: ExecPreview }) {
  const a = p.audience;
  return (
    <section aria-label="Dry run result" className="mt-4 flex flex-col gap-3">
      <p className="text-sm">
        <Badge tone={p.blocked ? "danger" : "success"}>{p.blocked ? "Blocked" : "Ready"}</Badge> Dry
        run only — {p.calls_placed} calls placed.
      </p>
      <CheckList checks={p.checks} />
      {a ? (
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          <Stat label="Snapshot total" value={a.total} />
          <Stat label="Eligible in snapshot" value={a.eligible} />
          <Stat label="Eligible now" value={a.eligible_now} />
          <Stat label="Needs review (not called)" value={a.review} />
        </div>
      ) : null}
      {a && Object.keys(a.excluded_now).length ? (
        <div>
          <h3 className="text-sm font-semibold">Excluded on live re-check</h3>
          <ul className="text-sm">
            {Object.entries(a.excluded_now).map(([k, n]) => (
              <li key={k}>
                {n} · {a.excluded_now_text[k] ?? k}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {p.schedule ? (
        <p className="text-sm text-panel-muted">
          Contact hours {p.schedule.windows.join(", ") || "—"} on {p.schedule.days.join(", ")} ·{" "}
          {p.schedule.strategy === "contact_local"
            ? "in each contact's local time"
            : p.schedule.timezone}
        </p>
      ) : null}
      <p className="text-xs text-panel-muted">{p.estimate_note}</p>
    </section>
  );
}

function Stat({ label, value }: { label: string; value: number | string | null }) {
  return (
    <div className="rounded-[var(--radius-sm)] border border-panel-border px-3 py-2">
      <div className="text-xs text-panel-muted">{label}</div>
      <div className="text-lg font-semibold tabular-nums">{value ?? "—"}</div>
    </div>
  );
}

// ------------------------------------------------------------------ live run

type ControlAction = "pause" | "resume" | "drain" | "cancel" | "emergency_stop";
const CONTROL_TEXT: Record<ControlAction, { title: string; body: string; label: string }> = {
  pause: {
    title: "Pause dispatch?",
    body: "No new calls are placed. Choose what happens to calls in progress.",
    label: "Pause",
  },
  resume: {
    title: "Resume dispatch?",
    body: "The campaign approval, agent, provider, voice engine and stops are re-checked first.",
    label: "Resume",
  },
  drain: {
    title: "Drain the queue?",
    body: "No new calls. Active calls finish; contacts still queued will NOT be called (expired). The run then completes.",
    label: "Drain",
  },
  cancel: {
    title: "Cancel this run?",
    body: "No new calls. Queued and retry-pending contacts are cancelled. This cannot be undone; the campaign becomes cancelled.",
    label: "Cancel run",
  },
  emergency_stop: {
    title: "Emergency stop this campaign?",
    body: "Dispatch stops immediately and every call in progress is hung up (where the provider supports it). Resuming needs a deliberate action.",
    label: "Emergency stop",
  },
};

function RunView({
  data,
  run,
  campaignId,
  onChanged,
  stale,
}: {
  data: ExecConsole;
  run: ExecRun;
  campaignId: string;
  onChanged: () => void;
  stale: boolean;
}) {
  const { ex, can } = useExecution();
  const s = data.summary;
  const u = data.usage;
  const [dialog, setDialog] = useState<ControlAction | null>(null);
  const [reason, setReason] = useState("");
  const [activeCalls, setActiveCalls] = useState<"let_finish" | "hang_up">("let_finish");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [tab, setTab] = useState("attempts");
  const live = LIVE.includes(run.status);

  async function act() {
    if (!dialog) return;
    setBusy(true);
    setErr(null);
    try {
      await ex!.control(campaignId, dialog === "emergency_stop" ? "emergency-stop" : dialog, {
        reason: reason.trim() || null,
        ...(dialog === "emergency_stop" ? { confirm: true } : {}),
        ...(dialog === "pause" || dialog === "cancel" ? { active_calls: activeCalls } : {}),
      });
      setDialog(null);
      onChanged();
    } catch (e) {
      setErr(describeError(e));
    } finally {
      setBusy(false);
    }
  }

  const meter = (key: string, label: string) => {
    const v = u?.[key];
    return (
      <LedMeter
        label={label}
        level={v && v[1] > 0 ? v[0] / v[1] : null}
        valueText={v ? `${v[0]} / ${v[1]}` : "—"}
      />
    );
  };
  const disabledFor = (a: ControlAction): string | undefined => {
    if (a === "emergency_stop") {
      if (!can.stop) return "Needs the emergency stop permission.";
    } else if (!can.execute) return "Needs the campaigns execute permission.";
    return run.controls[a] ? undefined : `Not available while ${run.status.replace(/_/g, " ")}.`;
  };

  return (
    <>
      <Device
        title="Dialer"
        subtitle={`${run.mode_label ?? run.mode} · campaign v${run.campaign_version ?? "—"} · agent ${run.agent.name ?? "—"} v${run.agent.version ?? "—"}`}
        status={
          <div className="flex flex-wrap gap-3">
            <Lamp on={run.status === "running" && !stale} label="Dialing" />
            <Lamp
              on={["pausing", "paused", "needs_attention"].includes(run.status)}
              label="Held"
              tone="warn"
            />
            <Lamp
              on={["stopping", "failed"].includes(run.status) || data.limits.emergency_stop}
              label="Stop"
              tone="bad"
            />
          </div>
        }
      >
        <p className="mb-3 text-sm" role="status">
          <span className="font-semibold">{RUN_TEXT[run.status] ?? run.status}</span>
          {run.pause_reason && ["paused", "pausing", "needs_attention"].includes(run.status)
            ? ` · ${run.pause_reason}`
            : ""}
          {run.end_reason && !live ? ` · ${run.end_reason}` : ""}
        </p>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
          <Readout label="Active calls" value={s ? String(s.attempts.active) : null} />
          <Readout label="Dispatched" value={s ? String(s.attempts.dispatched) : null} />
          <Readout label="Queued" value={s ? String(s.contacts.queued) : null} />
          <Readout label="Retry pending" value={s ? String(s.contacts.retry_pending) : null} />
          <Readout
            label="Opt-outs"
            value={s ? String(s.attempts.opt_outs) : null}
            tone={s?.attempts.opt_outs ? "warn" : undefined}
          />
          <Readout label="Elapsed" value={s ? fmtDuration(s.elapsed_s) : null} />
        </div>
        {live ? (
          <DeviceWell className="mt-3 grid gap-3 p-3 sm:grid-cols-2">
            {meter("campaign", "Campaign concurrency")}
            {meter("workspace", "Workspace concurrency")}
            {meter("provider", "Provider concurrency")}
            {meter("rate_per_minute", "Dispatches · last minute")}
          </DeviceWell>
        ) : null}
        {live && run.waiting_reason ? (
          <p className="mt-3 text-[12px] text-[var(--dev-warn)]" role="status">
            Waiting: {run.waiting_text ?? run.waiting_reason}
            {run.waiting_detail ? ` — ${run.waiting_detail}` : ""}
          </p>
        ) : null}
        <p className="mt-2 text-[11px] text-[var(--dev-muted)]">
          Worker last checked this run {run.last_tick_at ? relativeTime(run.last_tick_at) : "never"}
          {run.deadline_at
            ? ` · stops dispatching by ${new Date(run.deadline_at).toLocaleString()}`
            : ""}
          {` · caller ID ${run.caller_id ?? "—"} via ${run.provider?.name ?? "—"} (${run.provider?.environment ?? "—"})`}
        </p>
      </Device>

      {live ? (
        <div className="flex flex-wrap gap-2" aria-label="Execution controls" role="group">
          <Button
            variant="secondary"
            leadingIcon={<Pause size={14} />}
            disabledReason={disabledFor("pause")}
            onClick={() => open("pause")}
          >
            Pause
          </Button>
          <Button
            variant="secondary"
            leadingIcon={<Play size={14} />}
            disabledReason={disabledFor("resume")}
            onClick={() => open("resume")}
          >
            Resume
          </Button>
          <Button
            variant="secondary"
            leadingIcon={<Waves size={14} />}
            disabledReason={disabledFor("drain")}
            onClick={() => open("drain")}
          >
            Drain
          </Button>
          <Button
            variant="secondary"
            leadingIcon={<Square size={14} />}
            disabledReason={disabledFor("cancel")}
            onClick={() => open("cancel")}
          >
            Cancel run
          </Button>
          <Button
            variant="danger"
            leadingIcon={<OctagonX size={14} />}
            disabledReason={disabledFor("emergency_stop")}
            onClick={() => open("emergency_stop")}
          >
            Emergency stop
          </Button>
          <Button variant="ghost" leadingIcon={<RefreshCw size={14} />} onClick={onChanged}>
            Refresh
          </Button>
        </div>
      ) : null}

      {s ? (
        <Panel title="Operational summary">
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            <Stat label="Contacts in queue" value={s.contacts.total} />
            <Stat label="Contacts completed" value={s.contacts.completed} />
            <Stat label="Contacts excluded" value={s.contacts.excluded} />
            <Stat label="Contacts failed (review)" value={s.contacts.failed} />
            <Stat label="Attempts dispatched" value={s.attempts.dispatched} />
            <Stat label="Provider-confirmed outcomes" value={s.attempts.provider_confirmed} />
            <Stat label="Provider errors" value={s.attempts.provider_errors} />
            <Stat label="AI runtime errors" value={s.attempts.runtime_errors} />
          </div>
          {Object.keys(s.attempts.outcomes).length ? (
            <p className="mt-3 text-sm">
              Outcomes:{" "}
              {Object.entries(s.attempts.outcomes)
                .map(([k, n]) => `${k.replace(/_/g, " ")} ${n}`)
                .join(" · ")}
            </p>
          ) : null}
          {s.attempts.unknown ? (
            <p className="mt-2 flex items-center gap-1 text-sm text-warning-ink">
              <CircleAlert size={14} aria-hidden /> {s.attempts.unknown} attempt(s) have an
              unconfirmed provider state; they are reconciled with the provider and never re-sent
              automatically.
            </p>
          ) : null}
          <p className="mt-2 text-xs text-panel-muted">
            {s.definitions.contacts} {s.definitions.attempts}
          </p>
        </Panel>
      ) : null}

      <Panel title="Activity">
        <Tabs
          label="Execution details"
          value={tab}
          onValueChange={setTab}
          items={[
            {
              id: "attempts",
              label: "Attempts",
              content: (
                <AttemptsTable campaignId={campaignId} runId={run.id} refresh={data.server_time} />
              ),
            },
            {
              id: "contacts",
              label: "Contacts",
              content: (
                <JobsTable campaignId={campaignId} runId={run.id} refresh={data.server_time} />
              ),
            },
            {
              id: "events",
              label: "Events",
              content: (
                <EventsList campaignId={campaignId} runId={run.id} refresh={data.server_time} />
              ),
            },
          ]}
        />
      </Panel>

      <Dialog
        open={dialog !== null}
        onClose={() => setDialog(null)}
        title={dialog ? CONTROL_TEXT[dialog].title : ""}
        description={dialog ? CONTROL_TEXT[dialog].body : undefined}
      >
        <div className="flex flex-col gap-3">
          <Input
            label="Reason (recorded in the audit log)"
            value={reason}
            maxLength={300}
            onChange={(e) => setReason(e.target.value)}
          />
          {dialog === "pause" || dialog === "cancel" ? (
            <Select
              label="Calls in progress"
              value={activeCalls}
              onChange={(e) => setActiveCalls(e.target.value as "let_finish" | "hang_up")}
              options={[
                { value: "let_finish", label: "Let them finish (recommended)" },
                { value: "hang_up", label: "Hang up now (provider permitting)" },
              ]}
              hint={s ? `${s.attempts.active} call(s) in progress right now.` : undefined}
            />
          ) : null}
          {err ? <FormAlert tone="error">{err}</FormAlert> : null}
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setDialog(null)}>
              Back
            </Button>
            <Button
              variant={dialog === "emergency_stop" || dialog === "cancel" ? "danger" : "primary"}
              loading={busy}
              onClick={act}
              disabledReason={
                dialog === "emergency_stop" && !reason.trim() ? "Give a reason." : undefined
              }
            >
              {dialog ? CONTROL_TEXT[dialog].label : ""}
            </Button>
          </div>
        </div>
      </Dialog>
    </>
  );

  function open(a: ControlAction) {
    setReason("");
    setActiveCalls("let_finish");
    setErr(null);
    setDialog(a);
  }
}

// ------------------------------------------------------------------ tables

const STATUS_TONE: Record<string, "neutral" | "success" | "warning" | "danger" | "info"> = {
  completed: "success",
  failed: "danger",
  unknown: "warning",
  cancelled: "neutral",
  excluded: "neutral",
  expired: "neutral",
  retry_pending: "info",
  queued: "neutral",
};

function AttemptsTable({
  campaignId,
  runId,
  refresh,
}: {
  campaignId: string;
  runId: string;
  refresh: string;
}) {
  const { tid, ex, can } = useExecution();
  const [status, setStatus] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const res = useResource(
    tid ? `${tid}:exec-attempts:${runId}:${status}:${refresh}` : null,
    useCallback(
      (s: AbortSignal) => ex!.attempts(campaignId, runId, status || null, 0, { signal: s }),
      [ex, campaignId, runId, status],
    ),
  );
  const items = res.data?.items ?? [];
  return (
    <div className="flex flex-col gap-2">
      <div className="max-w-xs">
        <Select
          label="Status"
          value={status}
          onChange={(e) => setStatus(e.target.value)}
          options={[
            { value: "", label: "All attempts" },
            { value: "active", label: "In progress" },
            { value: "completed", label: "Completed" },
            { value: "failed", label: "Failed" },
            { value: "unknown", label: "Unknown (reconciling)" },
            { value: "cancelled", label: "Cancelled" },
          ]}
        />
      </div>
      {msg ? (
        <p role="status" className="text-sm">
          {msg}
        </p>
      ) : null}
      {res.error && !res.data ? (
        <ErrorState description={res.error} onRetry={res.reload} />
      ) : (
        <TableShell
          caption="Call attempts"
          columns={[
            { key: "c", header: "Contact" },
            { key: "n", header: "#", width: "w-10" },
            { key: "s", header: "State", width: "w-32" },
            { key: "o", header: "Outcome" },
            { key: "r", header: "Retry" },
            { key: "u", header: "Updated", width: "w-28" },
            { key: "a", header: "", width: "w-28" },
          ]}
          isEmpty={items.length === 0}
          empty={<span className="text-panel-muted">No attempts yet.</span>}
        >
          {items.map((a) => (
            <tr key={a.id} className="border-b border-panel-border align-top">
              <td className="py-2 pr-2">
                {a.contact.first_name ?? "—"}
                <div className="font-mono text-xs text-panel-muted">{a.contact.phone ?? "—"}</div>
              </td>
              <td className="py-2">{a.attempt_number}</td>
              <td className="py-2">
                <Badge tone={STATUS_TONE[a.status] ?? "info"}>{a.status.replace(/_/g, " ")}</Badge>
              </td>
              <td className="py-2 pr-2">
                {a.outcome_text ?? "—"}
                {a.safe_error_message ? (
                  <div className="text-xs text-danger-ink">{a.safe_error_message}</div>
                ) : null}
                {a.duration_ms !== null ? (
                  <div className="text-xs text-panel-muted">
                    {Math.round(a.duration_ms / 1000)} s (provider)
                  </div>
                ) : null}
              </td>
              <td className="py-2 pr-2 text-xs">
                {a.retry_decision ? String(a.retry_decision.reason ?? "") : "—"}
              </td>
              <td className="py-2 text-xs text-panel-muted">
                {a.updated_at ? relativeTime(a.updated_at) : "—"}
              </td>
              <td className="py-2">
                {[
                  "provider_pending",
                  "ringing",
                  "answered",
                  "runtime_connecting",
                  "in_call",
                ].includes(a.status) ? (
                  <Button
                    size="sm"
                    variant="secondary"
                    disabledReason={
                      can.execute ? undefined : "Needs the campaigns execute permission."
                    }
                    onClick={async () => {
                      try {
                        await ex!.terminate(a.id);
                        setMsg("Hang-up requested; the provider will confirm the end of the call.");
                        res.reload();
                      } catch (e) {
                        setMsg(describeError(e));
                      }
                    }}
                  >
                    End call
                  </Button>
                ) : a.call_id ? (
                  <Link className="text-xs underline" href={`/telephony/calls/${a.call_id}`}>
                    Call record
                  </Link>
                ) : null}
              </td>
            </tr>
          ))}
        </TableShell>
      )}
    </div>
  );
}

function JobsTable({
  campaignId,
  runId,
  refresh,
}: {
  campaignId: string;
  runId: string;
  refresh: string;
}) {
  const { tid, ex, can } = useExecution();
  const [status, setStatus] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const res = useResource(
    tid ? `${tid}:exec-jobs:${runId}:${status}:${refresh}` : null,
    useCallback(
      (s: AbortSignal) => ex!.jobs(campaignId, runId, status || null, 0, { signal: s }),
      [ex, campaignId, runId, status],
    ),
  );
  const items = res.data?.items ?? [];
  return (
    <div className="flex flex-col gap-2">
      <div className="max-w-xs">
        <Select
          label="Contact state"
          value={status}
          onChange={(e) => setStatus(e.target.value)}
          options={[
            { value: "", label: "All contacts" },
            { value: "open", label: "Waiting (queued / retry)" },
            { value: "active", label: "In a call" },
            { value: "completed", label: "Completed" },
            { value: "excluded", label: "Excluded" },
            { value: "failed", label: "Failed (review)" },
          ]}
        />
      </div>
      {msg ? (
        <p role="status" className="text-sm">
          {msg}
        </p>
      ) : null}
      {res.error && !res.data ? (
        <ErrorState description={res.error} onRetry={res.reload} />
      ) : (
        <TableShell
          caption="Contacts in this run"
          columns={[
            { key: "c", header: "Contact" },
            { key: "s", header: "State", width: "w-32" },
            { key: "n", header: "Attempts", width: "w-20" },
            { key: "w", header: "Why / next" },
            { key: "a", header: "", width: "w-24" },
          ]}
          isEmpty={items.length === 0}
          empty={<span className="text-panel-muted">No contacts.</span>}
        >
          {items.map((j) => (
            <tr key={j.id} className="border-b border-panel-border align-top">
              <td className="py-2 pr-2">
                {j.first_name ?? "—"}
                <div className="font-mono text-xs text-panel-muted">
                  {j.phone ?? "—"} · {j.timezone ?? "time zone unknown"}
                </div>
              </td>
              <td className="py-2">
                <Badge tone={STATUS_TONE[j.status] ?? "info"}>{j.status.replace(/_/g, " ")}</Badge>
              </td>
              <td className="py-2">{j.attempt_count}</td>
              <td className="py-2 pr-2 text-xs">
                {j.exclusion_text ??
                  j.last_outcome_text ??
                  (j.waiting_reason ? j.waiting_reason.replace(/_/g, " ").toLowerCase() : "—")}
                {j.next_eligible_at && ["queued", "retry_pending"].includes(j.status) ? (
                  <div className="text-panel-muted">
                    Not before {new Date(j.next_eligible_at).toLocaleString()}
                  </div>
                ) : null}
              </td>
              <td className="py-2">
                {["queued", "retry_pending"].includes(j.status) ? (
                  <Button
                    size="sm"
                    variant="ghost"
                    disabledReason={
                      can.execute ? undefined : "Needs the campaigns execute permission."
                    }
                    onClick={async () => {
                      try {
                        await ex!.cancelJob(campaignId, j.id);
                        setMsg("Contact removed from this run.");
                        res.reload();
                      } catch (e) {
                        setMsg(describeError(e));
                      }
                    }}
                  >
                    Skip
                  </Button>
                ) : null}
              </td>
            </tr>
          ))}
        </TableShell>
      )}
    </div>
  );
}

function EventsList({
  campaignId,
  runId,
  refresh,
}: {
  campaignId: string;
  runId: string;
  refresh: string;
}) {
  const { tid, ex } = useExecution();
  const [level, setLevel] = useState("");
  const res = useResource(
    tid ? `${tid}:exec-events:${runId}:${level}:${refresh}` : null,
    useCallback(
      (s: AbortSignal) => ex!.events(campaignId, runId, level || null, { signal: s }),
      [ex, campaignId, runId, level],
    ),
  );
  const items = res.data?.items ?? [];
  return (
    <div className="flex flex-col gap-2">
      <div className="max-w-xs">
        <Select
          label="Level"
          value={level}
          onChange={(e) => setLevel(e.target.value)}
          options={[
            { value: "", label: "All events" },
            { value: "warning", label: "Warnings" },
            { value: "error", label: "Errors" },
          ]}
        />
      </div>
      {res.error && !res.data ? <ErrorState description={res.error} onRetry={res.reload} /> : null}
      <ol className="flex flex-col gap-1 text-sm" aria-label="Execution events">
        {items.length === 0 ? <li className="text-panel-muted">No events.</li> : null}
        {items.map((e) => (
          <li
            key={e.id}
            className="flex flex-wrap items-baseline gap-2 border-b border-panel-border py-1"
          >
            <Badge
              tone={e.level === "error" ? "danger" : e.level === "warning" ? "warning" : "neutral"}
            >
              {e.level}
            </Badge>
            <span className="font-mono text-xs">{e.type}</span>
            <span className="text-xs text-panel-muted">
              {Object.entries(e.data)
                .filter(([, v]) => v !== null && v !== undefined && typeof v !== "object")
                .map(([k, v]) => `${k.replace(/_/g, " ")}: ${String(v)}`)
                .join(" · ")}
            </span>
            <span className="ml-auto text-xs text-panel-muted">{relativeTime(e.at)}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}
