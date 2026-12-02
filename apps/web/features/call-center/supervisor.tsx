"use client";

import { Pause, Play, RefreshCw, ShieldAlert, UserCog } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { Device, Lamp, LedMeter, Readout } from "@/components/device/device";
import { TowerLight } from "@/components/device/peripherals";
import { Badge, Button, Dialog, ErrorState, Input, Select, Skeleton } from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import type { CcSupervisor } from "@/lib/api/contracts";

import { CcTable } from "./table";
import {
  MANUAL_STATUSES,
  STALE_MS,
  STATUS_LABEL,
  STATUS_TONE,
  fmtSeconds,
  useCallCenterApi,
} from "./use-call-center";

const POLL_MS = 3000;

export function SupervisorDashboard() {
  const { cc, can } = useCallCenterApi();
  const [data, setData] = useState<CcSupervisor | null>(null);
  const [fetchedAt, setFetchedAt] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ tone: "error" | "success"; text: string } | null>(null);
  const [override, setOverride] = useState<{ userId: string; name: string } | null>(null);
  const [now, setNow] = useState(() => Date.now());

  const load = useCallback(() => {
    if (!cc) return;
    cc.supervisor()
      .then((d) => {
        setData(d);
        setFetchedAt(Date.now());
        setError(null);
      })
      .catch((e: unknown) => setError(describeError(e)));
  }, [cc]);
  useEffect(() => {
    const first = setTimeout(load, 0);
    const id = setInterval(load, POLL_MS);
    const tick = setInterval(() => setNow(Date.now()), 1000);
    return () => {
      clearTimeout(first);
      clearInterval(id);
      clearInterval(tick);
    };
  }, [load]);

  if (error && !data)
    return <ErrorState title="Couldn't load the supervisor view" description={error} />;
  if (!data || !cc) return <Skeleton className="h-96" />;
  const stale = fetchedAt == null || now - fetchedAt > STALE_MS;
  const drift = fetchedAt ? (now - fetchedAt) / 1000 : 0;
  const counts = (s: string) => data.agents.filter((a) => a.status === s).length;
  const longest = data.waiting.reduce((m, w) => Math.max(m, w.wait_s), 0);

  return (
    <div className="flex flex-col gap-4">
      <Device
        title="Floor status"
        subtitle={
          stale
            ? "Stale — not updated in the last 10 s"
            : `Updated ${new Date(data.generated_at).toLocaleTimeString()}`
        }
        status={
          <span className="flex items-end gap-3">
            <Lamp on={!stale} label={stale ? "Stale" : "Live"} tone={stale ? "warn" : "ok"} />
            <TowerLight
              label="Floor"
              red={data.alerts.some((a) => a.level === "critical")}
              amber={data.waiting.length > 0}
              green={data.agents.some((a) => a.status === "available")}
            />
          </span>
        }
      >
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
          <Readout label="Available" value={String(counts("available"))} tone="ok" />
          <Readout label="On calls" value={String(counts("on_call"))} tone="warn" />
          <Readout label="Wrap-up" value={String(counts("wrap_up"))} />
          <Readout label="Offline" value={String(counts("offline"))} />
          <Readout
            label="Waiting"
            value={String(data.waiting.length)}
            tone={data.waiting.length ? "warn" : undefined}
          />
          <Readout
            label="Longest wait"
            value={fmtSeconds(longest ? longest + drift : 0)}
            tone={longest > 120 ? "bad" : undefined}
          />
        </div>
        <div className="mt-3">
          <LedMeter
            label="Agents busy"
            level={
              data.agents.length
                ? (counts("on_call") + counts("wrap_up")) / data.agents.length
                : null
            }
            valueText={`${counts("on_call") + counts("wrap_up")} of ${data.agents.length}`}
          />
        </div>
        <p className="mt-2 text-xs text-[var(--dev-muted)]">
          Today: {data.today.offered_calls} queued calls (
          {Object.entries(data.today.by_status)
            .map(([k, v]) => `${v} ${k}`)
            .join(", ") || "none"}
          ). Listening in, whisper and barge are not available: calls are not on a conference
          bridge.
        </p>
      </Device>

      {data.alerts.length ? (
        <section aria-label="Alerts" className="flex flex-col gap-2">
          {data.alerts.map((a, i) => (
            <FormAlert key={i} tone={a.level === "critical" ? "error" : "info"}>
              <span className="inline-flex items-center gap-1">
                <ShieldAlert size={14} aria-hidden /> {a.message}
              </span>
            </FormAlert>
          ))}
        </section>
      ) : null}
      {msg ? <FormAlert tone={msg.tone}>{msg.text}</FormAlert> : null}

      <CcTable
        caption="Agents"
        columns={[
          { key: "name", header: "Agent" },
          { key: "status", header: "Status" },
          { key: "for", header: "For" },
          { key: "teams", header: "Teams / skills" },
          { key: "act", header: "", width: "w-44" },
        ]}
        rows={data.agents.map((a) => ({
          id: a.user_id,
          cells: {
            name: a.name,
            status: (
              <span className="inline-flex items-center gap-1.5">
                <Badge
                  tone={
                    STATUS_TONE[a.status] === "ok"
                      ? "success"
                      : STATUS_TONE[a.status] === "warn"
                        ? "warning"
                        : STATUS_TONE[a.status] === "bad"
                          ? "danger"
                          : "neutral"
                  }
                >
                  {STATUS_LABEL[a.status] ?? a.status}
                </Badge>
                {a.reason ? <span className="text-xs text-panel-muted">{a.reason}</span> : null}
              </span>
            ),
            for: fmtSeconds(a.status_for_s != null ? a.status_for_s + drift : null),
            teams: `${a.teams.join(", ")}${a.skills.length ? ` · ${a.skills.join(", ")}` : ""}`,
            act: (
              <Button
                size="sm"
                variant="secondary"
                leadingIcon={<UserCog size={14} />}
                disabledReason={
                  !can.teamManage
                    ? "You need team management permission."
                    : a.status === "on_call"
                      ? "The agent is on a call."
                      : undefined
                }
                onClick={() => setOverride({ userId: a.user_id, name: a.name })}
              >
                Change status
              </Button>
            ),
          },
        }))}
        empty="No agents in any team yet. Add people under Setup → Teams."
      />

      <div className="grid gap-4 lg:grid-cols-2">
        <CcTable
          caption="Waiting callers"
          columns={[
            { key: "queue", header: "Queue" },
            { key: "wait", header: "Waiting" },
            { key: "state", header: "State" },
          ]}
          rows={data.waiting.map((w) => ({
            id: w.entry_id,
            cells: {
              queue: w.queue,
              wait: fmtSeconds(w.wait_s + drift),
              state:
                w.status === "offered" ? `Offered to ${w.offered_to ?? "an agent"}` : "In queue",
            },
          }))}
          empty="Nobody is waiting."
        />
        <CcTable
          caption="Active calls"
          columns={[
            { key: "agent", header: "Agent" },
            { key: "dir", header: "Direction" },
            { key: "talk", header: "Talk time" },
            { key: "mon", header: "Monitor", width: "w-56" },
          ]}
          rows={data.active_calls.map((c) => ({
            id: c.call_id,
            cells: {
              agent: c.agent,
              dir: c.direction,
              talk: fmtSeconds(c.talk_s != null ? c.talk_s + drift : null),
              mon: (
                <MonitorControls
                  callId={c.call_id}
                  mode={c.my_monitor_mode ?? null}
                  reason={
                    !data.monitoring_enabled
                      ? "Monitoring is off (Setup → Call handling, with a caller disclosure)."
                      : !c.in_room
                        ? "This call has no call room (plain dial)."
                        : undefined
                  }
                  onChange={(mode) =>
                    cc
                      .monitor(c.call_id, mode)
                      .then(() => {
                        setMsg({
                          tone: "success",
                          text: mode
                            ? `Dialling you in (${mode}). The agent is told.`
                            : "You left the call.",
                        });
                        load();
                      })
                      .catch((e: unknown) => setMsg({ tone: "error", text: describeError(e) }))
                  }
                />
              ),
            },
          }))}
          empty="No calls in progress."
        />
      </div>

      <CcTable
        caption="Queues"
        columns={[
          { key: "name", header: "Queue" },
          { key: "state", header: "State" },
          { key: "waiting", header: "Waiting" },
          { key: "act", header: "", width: "w-44" },
        ]}
        rows={data.queues.map((q) => ({
          id: q.id,
          cells: {
            name: q.name,
            state: q.paused
              ? "Paused"
              : !q.enabled
                ? "Disabled"
                : q.open_now
                  ? "Open"
                  : "Closed (hours)",
            waiting: `${q.waiting ?? 0} · longest ${fmtSeconds(q.longest_wait_s ?? 0)}`,
            act: (
              <Button
                size="sm"
                variant="secondary"
                leadingIcon={q.paused ? <Play size={14} /> : <Pause size={14} />}
                disabledReason={
                  can.queueManage ? undefined : "You need queue management permission."
                }
                onClick={() =>
                  cc
                    .pauseQueue(q.id, !q.paused)
                    .then(() => {
                      setMsg({
                        tone: "success",
                        text: `${q.name} ${q.paused ? "resumed" : "paused"}.`,
                      });
                      load();
                    })
                    .catch((e: unknown) => setMsg({ tone: "error", text: describeError(e) }))
                }
              >
                {q.paused ? `Resume ${q.name}` : `Pause ${q.name}`}
              </Button>
            ),
          },
        }))}
        empty="No queues yet."
      />

      <CcTable
        caption="Telephony providers"
        columns={[
          { key: "name", header: "Provider" },
          { key: "status", header: "Status" },
          { key: "last", header: "Last provider event" },
        ]}
        rows={data.providers.map((p) => ({
          id: p.id,
          cells: {
            name: p.name,
            status: p.enabled ? p.status : "disabled",
            last: p.last_event_at ? new Date(p.last_event_at).toLocaleString() : "never",
          },
        }))}
        empty="No telephony provider connected."
      />
      <div>
        <Button
          variant="ghost"
          tone="shell"
          size="sm"
          leadingIcon={<RefreshCw size={14} />}
          onClick={load}
        >
          Refresh now
        </Button>
      </div>
      <OverrideDialog
        target={override}
        onClose={() => setOverride(null)}
        onSave={async (status, reason) => {
          await cc.override(override!.userId, status, reason);
          setMsg({ tone: "success", text: `${override!.name}: status changed.` });
          setOverride(null);
          load();
        }}
      />
    </div>
  );
}

function OverrideDialog({
  target,
  onClose,
  onSave,
}: {
  target: { userId: string; name: string } | null;
  onClose: () => void;
  onSave: (status: string, reason: string) => Promise<void>;
}) {
  const [status, setStatus] = useState("break");
  const [reason, setReason] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <Dialog
      open={target != null}
      onClose={onClose}
      title={`Change status: ${target?.name ?? ""}`}
      description="The agent sees the change and your reason. It is recorded in the audit log."
      footer={
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button
            loading={busy}
            disabledReason={
              reason.trim().length >= 3 ? undefined : "Give a reason (3+ characters)."
            }
            onClick={() => {
              setBusy(true);
              setErr(null);
              onSave(status, reason.trim())
                .then(() => setReason(""))
                .catch((e: unknown) => setErr(describeError(e)))
                .finally(() => setBusy(false));
            }}
          >
            Change status
          </Button>
        </div>
      }
    >
      <div className="flex flex-col gap-3">
        <Select
          label="New status"
          value={status}
          onChange={(e) => setStatus(e.target.value)}
          options={MANUAL_STATUSES.map((s) => ({ value: s, label: STATUS_LABEL[s] ?? s }))}
        />
        <Input
          label="Reason"
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          maxLength={180}
        />
        {err ? <FormAlert tone="error">{err}</FormAlert> : null}
      </div>
    </Dialog>
  );
}

function MonitorControls({
  callId,
  mode,
  reason,
  onChange,
}: {
  callId: string;
  mode: string | null;
  reason?: string;
  onChange: (mode: string | null) => void;
}) {
  const { can } = useCallCenterApi();
  const modes = [
    { id: "listen", label: "Listen", ok: can.monitor },
    { id: "whisper", label: "Whisper", ok: can.whisper },
    { id: "barge", label: "Barge", ok: can.barge },
  ];
  return (
    <span
      role="group"
      aria-label={`Monitor call ${callId.slice(0, 8)}`}
      className="flex flex-wrap gap-1"
    >
      {modes.map((m) => (
        <Button
          key={m.id}
          size="sm"
          variant={mode === m.id ? "primary" : "secondary"}
          aria-pressed={mode === m.id}
          disabledReason={
            reason ?? (m.ok ? undefined : `You need the ${m.label.toLowerCase()} permission.`)
          }
          onClick={() => onChange(m.id)}
        >
          {m.label}
        </Button>
      ))}
      {mode ? (
        <Button size="sm" variant="ghost" onClick={() => onChange(null)}>
          Leave
        </Button>
      ) : null}
    </span>
  );
}
