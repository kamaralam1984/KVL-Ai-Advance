"use client";

import {
  ArrowRightLeft,
  Bot,
  Pause,
  Play,
  Users,
  Headphones,
  Mic,
  MicOff,
  Phone,
  PhoneIncoming,
  PhoneOff,
  Save,
  Search,
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";

import { Device, DeviceWell, Lamp, Readout } from "@/components/device/device";
import { PushButton } from "@/components/device/switches";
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
} from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import { api } from "@/lib/api/client";
import type { CcAssist, CcCaller, CcRoom, CcWorkspace } from "@/lib/api/contracts";

import {
  MANUAL_STATUSES,
  STALE_MS,
  STATUS_LABEL,
  STATUS_TONE,
  fmtSeconds,
  useCallCenterApi,
  useCcResource,
  useWorkspace,
} from "./use-call-center";
import { type IncomingState, useIncomingSoftphone } from "./use-incoming-softphone";
import { useMicPolicyDocument } from "@/lib/audio/mic-policy";

const TERMINAL = new Set(["completed", "busy", "no_answer", "failed", "cancelled", "rejected"]);

function useNow(ms = 1000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), ms);
    return () => clearInterval(id);
  }, [ms]);
  return now;
}

function secondsSince(iso: string | null | undefined, now: number): number | null {
  return iso ? Math.max(0, (now - Date.parse(iso)) / 1000) : null;
}

export function AgentWorkspace() {
  useMicPolicyDocument(); // the browser softphone needs the call-center microphone policy
  const { tid, can } = useCallCenterApi();
  const { cc, data, error, fetchedAt, reload, sessionId, replaced } = useWorkspace();
  const [msg, setMsg] = useState<{ tone: "error" | "success"; text: string } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const now = useNow();
  const providerId = useCcResource(tid ? `cc-dialer-config:${tid}` : null, (signal) =>
    api.dialer(tid!).config({ signal }),
  );
  const firstProvider = providerId.data?.providers.find((p) => p.usable && p.softphone)?.id ?? null;
  const getToken = useCallback(() => {
    if (!cc || !firstProvider) return Promise.reject(new Error("No softphone provider."));
    return cc.softphoneToken(firstProvider);
  }, [cc, firstProvider]);
  const phone = useIncomingSoftphone(getToken);

  const run = async (key: string, fn: () => Promise<unknown>, ok?: string) => {
    setBusy(key);
    setMsg(null);
    try {
      await fn();
      if (ok) setMsg({ tone: "success", text: ok });
      await reload();
    } catch (err) {
      setMsg({ tone: "error", text: describeError(err) });
    } finally {
      setBusy(null);
    }
  };

  if (error && !data) return <ErrorState title="Couldn't load the workspace" description={error} />;
  if (!data || !cc) return <Skeleton className="h-96" />;
  const p = data.presence;
  const stale = fetchedAt == null || now - fetchedAt > STALE_MS;
  const statusFor = secondsSince(p.since, now);
  const wrapLeft = p.wrap_up_until ? Math.max(0, (Date.parse(p.wrap_up_until) - now) / 1000) : null;
  const softphone = data.channel?.kind === "softphone";

  return (
    <div className="grid gap-4 xl:grid-cols-[minmax(320px,380px)_1fr]">
      <div className="flex flex-col gap-4">
        <Device
          title="Agent console"
          subtitle={stale ? "Connection stale — data may be out of date" : "Live"}
          status={
            <Lamp
              on={p.status !== "offline"}
              label={STATUS_LABEL[p.status] ?? p.status}
              tone={STATUS_TONE[p.status]}
            />
          }
        >
          {replaced ? (
            <p role="alert" className="mb-3 text-xs text-[var(--dev-warn,#f5b400)]">
              This account is also open in another tab or device. The newest one keeps the lease.
            </p>
          ) : null}
          <div className="grid grid-cols-2 gap-2">
            <Readout
              label="Status"
              value={STATUS_LABEL[p.status] ?? p.status}
              tone={STATUS_TONE[p.status]}
            />
            <Readout label="For" value={fmtSeconds(statusFor)} />
            {wrapLeft != null && p.status === "wrap_up" ? (
              <Readout label="Wrap-up left" value={fmtSeconds(wrapLeft)} tone="warn" />
            ) : null}
            <Readout
              label="Offers"
              value={String(data.offers.length)}
              tone={data.offers.length ? "warn" : undefined}
            />
          </div>
          <DeviceWell className="mt-3">
            <div role="group" aria-label="Set my status" className="flex flex-wrap gap-3">
              {MANUAL_STATUSES.map((s) => (
                <PushButton
                  key={s}
                  caption
                  size={40}
                  label={STATUS_LABEL[s] ?? s}
                  color={
                    s === "available"
                      ? "green"
                      : s === "busy" || s === "do_not_disturb"
                        ? "red"
                        : s === "offline"
                          ? "gold"
                          : "amber"
                  }
                  pressed={p.stored_status === s}
                  disabledReason={
                    busy === `status:${s}`
                      ? "Saving…"
                      : !can.presence
                        ? "You don't have permission to change your status."
                        : p.status === "on_call"
                          ? "Your status changes when the call ends."
                          : undefined
                  }
                  onPress={() =>
                    void run(`status:${s}`, () =>
                      cc.setPresence({ session_id: sessionId, status: s, version: p.version }),
                    )
                  }
                />
              ))}
            </div>
          </DeviceWell>
          <div className="mt-3 text-xs text-[var(--dev-muted)]">
            {!data.member_of_team ? (
              <p>You are not in a call-center team yet, so no queue calls are offered to you.</p>
            ) : null}
            {data.channel == null ? (
              <p>
                No phone set: queue calls cannot reach you.{" "}
                <Link href="/dialer" className="underline">
                  Set your bridge phone or softphone in the dialer
                </Link>
                .
              </p>
            ) : softphone ? (
              <p>Calls ring in this browser (softphone).</p>
            ) : (
              <p>Calls ring your phone {data.channel.phone}.</p>
            )}
          </div>
          {softphone ? <SoftphonePanel phone={phone} canStart={Boolean(firstProvider)} /> : null}
        </Device>
        {msg ? <FormAlert tone={msg.tone}>{msg.text}</FormAlert> : null}
        <Offers
          data={data}
          now={now}
          fetchedAt={fetchedAt}
          busy={busy}
          run={run}
          onAccept={phone.expectCall}
        />
      </div>
      <div className="flex min-w-0 flex-col gap-4">
        {data.current ? (
          <CurrentCall data={data} run={run} busy={busy} phone={phone} now={now} />
        ) : (
          <Panel>
            <EmptyState
              icon={<Headphones size={20} />}
              title="No active call"
              description={
                p.status === "available"
                  ? "Waiting for the next queue call. Offers appear on the left."
                  : "Set yourself Available to receive queue calls."
              }
            />
          </Panel>
        )}
        <QueuesStrip data={data} />
        {can.outbound ? <DialOut disabled={Boolean(p.current_call_id)} onDone={reload} /> : null}
      </div>
    </div>
  );
}

function SoftphonePanel({
  phone,
  canStart,
}: {
  phone: ReturnType<typeof useIncomingSoftphone>;
  canStart: boolean;
}) {
  const label: Record<IncomingState, string> = {
    off: "Browser not connected",
    registering: "Connecting…",
    ready: "Ready for calls",
    ringing: "Ringing",
    in_call: "In call",
    error: "Error",
  };
  return (
    <DeviceWell className="mt-3">
      <div className="flex flex-wrap items-center gap-2">
        <Lamp
          on={phone.state === "ready" || phone.state === "in_call" || phone.state === "ringing"}
          label={label[phone.state]}
          tone={phone.state === "error" ? "bad" : phone.state === "ringing" ? "warn" : "ok"}
        />
        {phone.state === "off" || phone.state === "error" ? (
          <Button
            size="sm"
            tone="shell"
            leadingIcon={<Headphones size={14} />}
            onClick={() => void phone.start()}
            disabledReason={canStart ? undefined : "No provider has the browser softphone enabled."}
          >
            Connect browser
          </Button>
        ) : null}
        {phone.state === "ringing" ? (
          <>
            <Button size="sm" variant="success" onClick={phone.answer}>
              Answer
            </Button>
            <Button size="sm" variant="danger" onClick={phone.reject}>
              Reject
            </Button>
          </>
        ) : null}
      </div>
      {phone.error ? <p className="mt-2 text-xs text-red-300">{phone.error}</p> : null}
    </DeviceWell>
  );
}

function callerLine(c: CcCaller): string {
  return c.lead?.name ?? c.number ?? "Unknown caller";
}

function Offers({
  data,
  now,
  fetchedAt,
  busy,
  run,
  onAccept,
}: {
  data: CcWorkspace;
  now: number;
  fetchedAt: number | null;
  busy: string | null;
  run: (key: string, fn: () => Promise<unknown>, ok?: string) => Promise<void>;
  onAccept: () => void;
}) {
  const { cc } = useCallCenterApi();
  if (!data.offers.length || !cc) return null;
  const drift = fetchedAt ? (now - fetchedAt) / 1000 : 0;
  return (
    <section aria-label="Incoming offers" className="flex flex-col gap-2">
      {data.offers.map((o) => {
        const left = o.expires_at ? Math.max(0, (Date.parse(o.expires_at) - now) / 1000) : null;
        return (
          <div
            key={o.entry_id}
            role="alert"
            className="rounded-[var(--radius-md)] border border-amber-400/60 bg-amber-50 p-3 text-amber-950 dark:bg-amber-950/40 dark:text-amber-50"
          >
            <div className="flex items-center gap-2 font-semibold">
              <PhoneIncoming size={16} aria-hidden /> {o.queue}: {callerLine(o.caller)}
            </div>
            <p className="mt-1 text-xs">
              Waiting {fmtSeconds(o.wait_s + drift)} · offer ends in {fmtSeconds(left)}
              {o.transfers ? ` · transferred ${o.transfers}×` : ""}
              {o.caller.lead?.do_not_contact ? " · on do-not-call list" : ""}
            </p>
            <div className="mt-2 flex gap-2">
              <Button
                size="sm"
                variant="success"
                loading={busy === `accept:${o.entry_id}`}
                disabledReason={left === 0 ? "This offer expired." : undefined}
                onClick={() =>
                  run(
                    `accept:${o.entry_id}`,
                    async () => {
                      onAccept();
                      await cc.accept(o.entry_id);
                    },
                    "Connecting the caller…",
                  )
                }
              >
                Accept
              </Button>
              <Button
                size="sm"
                variant="secondary"
                loading={busy === `decline:${o.entry_id}`}
                onClick={() => run(`decline:${o.entry_id}`, () => cc.decline(o.entry_id))}
              >
                Decline
              </Button>
            </div>
          </div>
        );
      })}
    </section>
  );
}

function CurrentCall({
  data,
  run,
  busy,
  phone,
  now,
}: {
  data: CcWorkspace;
  run: (key: string, fn: () => Promise<unknown>, ok?: string) => Promise<void>;
  busy: string | null;
  phone: ReturnType<typeof useIncomingSoftphone>;
  now: number;
}) {
  const { cc, can } = useCallCenterApi();
  const c = data.current!;
  const [transferOpen, setTransferOpen] = useState<"blind" | "consult" | null>(null);
  const ended = TERMINAL.has(c.status);
  const room = c.room ?? null;
  const muted = caps_muted(c.capabilities, room, phone.muted);
  const talk = ended ? c.duration_seconds : secondsSince(c.answered_at, now);
  const lead = c.caller.lead;
  const caps = c.capabilities;
  const unsupported = Object.entries(caps).filter(
    ([k, v]) => !v.supported && !["accept", "hangup", "transfer_blind"].includes(k),
  );
  if (!cc) return null;
  return (
    <Device
      title={ended ? "Call ended" : "Live call"}
      subtitle={`${c.direction === "inbound" ? "Inbound" : "Outbound"}${c.queue ? ` · ${c.queue}` : ""}`}
      status={
        <Lamp on={!ended} label={c.status.replace("_", " ")} tone={ended ? undefined : "ok"} />
      }
    >
      <div className="grid gap-3 md:grid-cols-[1fr_1fr]">
        <div className="flex flex-col gap-2">
          <div className="grid grid-cols-2 gap-2">
            <Readout label="Caller" value={callerLine(c.caller)} />
            <Readout label="Talk time" value={fmtSeconds(talk)} />
          </div>
          {lead ? (
            <DeviceWell>
              <p className="text-sm font-semibold">{lead.name}</p>
              <p className="text-xs text-[var(--dev-muted)]">
                {[lead.company, lead.status].filter(Boolean).join(" · ") || "CRM contact"}
              </p>
              {lead.do_not_contact ? (
                <Badge tone="danger" surface="shell" className="mt-1">
                  Do not contact
                </Badge>
              ) : null}
              {can.workspace ? (
                <Link className="mt-1 block text-xs underline" href={`/crm/leads/${lead.id}`}>
                  Open in CRM
                </Link>
              ) : null}
            </DeviceWell>
          ) : (
            <p className="text-xs text-[var(--dev-muted)]">No CRM contact matches this number.</p>
          )}
          {c.script ? (
            <DeviceWell>
              <p className="mb-1 text-[11px] font-bold tracking-widest uppercase text-[var(--dev-muted)]">
                Script
              </p>
              <p className="text-sm whitespace-pre-wrap">{c.script}</p>
            </DeviceWell>
          ) : null}
        </div>
        <div className="flex flex-col gap-2">
          {room ? <RoomPanel room={room} /> : null}
          <div role="group" aria-label="Call controls" className="flex flex-wrap gap-1.5">
            <Button
              tone="shell"
              variant="danger"
              size="sm"
              leadingIcon={<PhoneOff size={14} />}
              loading={busy === "hangup"}
              disabledReason={ended ? "The call has ended." : (caps.hangup?.reason ?? undefined)}
              onClick={() => run("hangup", () => cc.hangup(c.call_id))}
            >
              Hang up
            </Button>
            <Button
              tone="shell"
              variant="secondary"
              size="sm"
              aria-pressed={Boolean(room?.customer_held)}
              leadingIcon={room?.customer_held ? <Play size={14} /> : <Pause size={14} />}
              loading={busy === "hold"}
              disabledReason={
                ended
                  ? "The call has ended."
                  : !can.hold
                    ? "You don't have permission to hold calls."
                    : caps.hold?.supported
                      ? undefined
                      : (caps.hold?.reason ?? "Not supported.")
              }
              onClick={() => run("hold", () => cc.hold(c.call_id, !room?.customer_held))}
            >
              {room?.customer_held ? "Resume" : "Hold"}
            </Button>
            <Button
              tone="shell"
              variant="secondary"
              size="sm"
              aria-pressed={muted}
              leadingIcon={muted ? <MicOff size={14} /> : <Mic size={14} />}
              loading={busy === "mute"}
              disabledReason={
                ended
                  ? "The call has ended."
                  : caps.mute?.supported || phone.state === "in_call"
                    ? undefined
                    : (caps.mute?.reason ?? "Not supported.")
              }
              onClick={() =>
                caps.mute?.supported
                  ? run("mute", () => cc.mute(c.call_id, !muted))
                  : phone.toggleMute()
              }
            >
              {muted ? "Unmute" : "Mute"}
            </Button>
            <Button
              tone="shell"
              variant="secondary"
              size="sm"
              leadingIcon={<ArrowRightLeft size={14} />}
              disabledReason={
                ended
                  ? "The call has ended."
                  : !can.transfer
                    ? "You don't have permission to transfer calls."
                    : caps.transfer_blind?.supported
                      ? undefined
                      : (caps.transfer_blind?.reason ?? "Not supported.")
              }
              onClick={() => setTransferOpen("blind")}
            >
              Transfer
            </Button>
            <Button
              tone="shell"
              variant="secondary"
              size="sm"
              leadingIcon={<Users size={14} />}
              disabledReason={
                ended
                  ? "The call has ended."
                  : room?.consulting
                    ? "A consultation is already in progress."
                    : !can.transfer
                      ? "You don't have permission to transfer calls."
                      : caps.consult?.supported
                        ? undefined
                        : (caps.consult?.reason ?? "Not supported.")
              }
              onClick={() => setTransferOpen("consult")}
            >
              Consult
            </Button>
          </div>
          {room?.consulting && !ended ? (
            <div
              role="group"
              aria-label="Consultation"
              className="flex flex-wrap items-center gap-1.5"
            >
              <span className="text-xs text-[var(--dev-muted)]">
                {room.customer_held ? "Customer on hold while you consult." : "3-way call."}
              </span>
              <Button
                size="sm"
                tone="shell"
                variant="secondary"
                loading={busy === "three_way"}
                disabledReason={room.customer_held ? undefined : "Already a 3-way call."}
                onClick={() =>
                  run("three_way", () => cc.consult(c.call_id, { action: "three_way" }))
                }
              >
                Join all (3-way)
              </Button>
              <Button
                size="sm"
                tone="shell"
                variant="success"
                loading={busy === "complete"}
                onClick={() =>
                  run(
                    "complete",
                    () => cc.consult(c.call_id, { action: "complete" }),
                    "Transferred. You are in wrap-up.",
                  )
                }
              >
                Complete transfer
              </Button>
              <Button
                size="sm"
                tone="shell"
                variant="ghost"
                loading={busy === "cancel"}
                onClick={() => run("cancel", () => cc.consult(c.call_id, { action: "cancel" }))}
              >
                Cancel consult
              </Button>
            </div>
          ) : null}
          {phone.state === "in_call" ? <Keypad onDigit={phone.sendDigits} /> : null}
          <details className="text-xs text-[var(--dev-muted)]">
            <summary className="cursor-pointer">
              Not available on this call ({unsupported.length})
            </summary>
            <ul className="mt-1 list-disc pl-4">
              {unsupported.map(([k, v]) => (
                <li key={k}>
                  <span className="font-semibold capitalize">{k.replace("_", " ")}</span>:{" "}
                  {v.reason}
                </li>
              ))}
            </ul>
          </details>
          <Assist callId={c.call_id} />
        </div>
      </div>
      {ended && !c.wrapped_up ? (
        <WrapUp callId={c.call_id} onDone={() => run("noop", async () => undefined)} />
      ) : null}
      {ended && c.wrapped_up ? (
        <p className="mt-3 text-xs text-[var(--dev-muted)]">Wrap-up saved.</p>
      ) : null}
      <TransferDialog
        key={transferOpen ?? "closed"}
        open={transferOpen != null}
        mode={transferOpen ?? "blind"}
        onClose={() => setTransferOpen(null)}
        callId={c.call_id}
        queues={data.queues}
        onDone={() =>
          run(
            "noop",
            async () => undefined,
            transferOpen === "consult"
              ? "Calling them — the customer is on hold."
              : "Call transferred.",
          )
        }
      />
    </Device>
  );
}

function caps_muted(
  caps: Record<string, { supported: boolean }>,
  room: CcRoom | null,
  local: boolean,
): boolean {
  return caps.mute?.supported && room ? room.my_muted : local;
}

const ROLE_LABEL: Record<string, string> = {
  customer: "Customer",
  agent: "Agent",
  consult: "Consulting",
  supervisor: "Supervisor",
};
const MODE_LABEL: Record<string, string> = {
  listen: "listening",
  whisper: "whispering to the agent",
  barge: "joined the call",
};

function RoomPanel({ room }: { room: CcRoom }) {
  const sup = room.participants.filter((x) => x.role === "supervisor" && x.status === "joined");
  return (
    <DeviceWell>
      <div className="flex flex-wrap items-center gap-2">
        {room.recording ? <Lamp on label="Recording" tone="bad" /> : null}
        {room.customer_held ? <Lamp on label="Customer on hold" tone="warn" /> : null}
      </div>
      {sup.length ? (
        <p role="status" className="mt-1 text-xs font-semibold text-amber-300">
          {sup
            .map((x) => `${x.name ?? "A supervisor"} is ${MODE_LABEL[x.monitor_mode ?? "listen"]}`)
            .join(" · ")}
        </p>
      ) : null}
      <ul aria-label="On this call" className="mt-1 flex flex-col gap-0.5 text-xs">
        {room.participants.map((x, i) => (
          <li key={i} className="flex flex-wrap gap-1.5">
            <span className="font-semibold">
              {x.is_me ? "You" : (x.name ?? ROLE_LABEL[x.role])}
            </span>
            <span className="text-[var(--dev-muted)]">
              {ROLE_LABEL[x.role] ?? x.role} · {x.status === "connecting" ? "ringing" : x.status}
              {x.muted ? " · muted" : ""}
              {x.held ? " · on hold" : ""}
            </span>
          </li>
        ))}
      </ul>
    </DeviceWell>
  );
}

function Keypad({ onDigit }: { onDigit: (d: string) => void }) {
  return (
    <div role="group" aria-label="Keypad (sends tones)" className="grid w-40 grid-cols-3 gap-1">
      {["1", "2", "3", "4", "5", "6", "7", "8", "9", "*", "0", "#"].map((d) => (
        <button
          key={d}
          type="button"
          onClick={() => onDigit(d)}
          aria-label={d === "*" ? "Star" : d === "#" ? "Pound" : d}
          className="kvl-bronze-key h-8 rounded-[var(--radius-sm)] text-sm font-semibold active:scale-[0.96] motion-reduce:active:scale-100"
        >
          {d}
        </button>
      ))}
    </div>
  );
}

function Assist({ callId }: { callId: string }) {
  const { cc } = useCallCenterApi();
  const [q, setQ] = useState("");
  const [res, setRes] = useState<CcAssist | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <DeviceWell>
      <form
        className="flex items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (!cc || q.trim().length < 2) return;
          setBusy(true);
          setErr(null);
          cc.assist(callId, q.trim())
            .then(setRes)
            .catch((x: unknown) => setErr(describeError(x)))
            .finally(() => setBusy(false));
        }}
      >
        <div className="flex-1">
          <Input
            label="Ask the knowledge base"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            maxLength={300}
            placeholder="e.g. refund policy"
          />
        </div>
        <Button
          type="submit"
          size="sm"
          tone="shell"
          leadingIcon={<Search size={14} />}
          loading={busy}
        >
          Search
        </Button>
      </form>
      {err ? <p className="mt-2 text-xs text-red-300">{err}</p> : null}
      {res ? (
        <div className="mt-2" aria-live="polite">
          <p className="flex items-center gap-1 text-[11px] font-bold tracking-wider uppercase text-[var(--dev-muted)]">
            <Bot size={12} aria-hidden /> {res.label}
          </p>
          {res.passages.length === 0 ? (
            <p className="text-xs">No matching passages in your knowledge base.</p>
          ) : (
            <ul className="mt-1 flex flex-col gap-1.5">
              {res.passages.map((p, i) => (
                <li key={i} className="text-xs">
                  <span className="font-semibold">{p.title}</span>{" "}
                  <span className="text-[var(--dev-muted)]">({p.collection})</span>
                  <p className="line-clamp-4">{p.text}</p>
                </li>
              ))}
            </ul>
          )}
          {res.degraded_reason ? (
            <p className="mt-1 text-[11px] text-[var(--dev-muted)]">
              Keyword search only: {res.degraded_reason}
            </p>
          ) : null}
        </div>
      ) : null}
    </DeviceWell>
  );
}

function WrapUp({ callId, onDone }: { callId: string; onDone: () => void }) {
  const { tid, cc } = useCallCenterApi();
  const codes = useCcResource(tid ? `cc-codes:${tid}` : null, (signal) =>
    cc!.dispositions({ signal }),
  );
  const [code, setCode] = useState("");
  const [notes, setNotes] = useState("");
  const [when, setWhen] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const enabled = useMemo(() => (codes.data?.items ?? []).filter((c) => c.enabled), [codes.data]);
  const chosen = enabled.find((c) => c.id === code);
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
  return (
    <form
      aria-label="Wrap-up"
      className="mt-4 grid gap-2 border-t border-[var(--dev-border)] pt-3 md:grid-cols-2"
      onSubmit={(e) => {
        e.preventDefault();
        if (!cc || !code) return;
        setBusy(true);
        setErr(null);
        cc.wrapUp(callId, {
          disposition_code_id: code,
          notes: notes.trim() || null,
          follow_up_at: when ? new Date(when).toISOString() : null,
          follow_up_timezone: when ? tz : null,
        })
          .then(onDone)
          .catch((x: unknown) => setErr(describeError(x)))
          .finally(() => setBusy(false));
      }}
    >
      <Select
        label="Outcome"
        value={code}
        onChange={(e) => setCode(e.target.value)}
        options={[
          { value: "", label: "Choose…" },
          ...enabled.map((c) => ({ value: c.id, label: c.label })),
        ]}
        required
      />
      <Input
        label={chosen?.requires_follow_up ? "Follow-up (required)" : "Follow-up (optional)"}
        type="datetime-local"
        value={when}
        onChange={(e) => setWhen(e.target.value)}
        required={chosen?.requires_follow_up}
        hint={`Your time zone: ${tz}`}
      />
      <label className="flex flex-col gap-1 text-sm md:col-span-2">
        <span>{chosen?.requires_note ? "Notes (required)" : "Notes"}</span>
        <textarea
          className="min-h-20 rounded-[var(--radius-sm)] border border-[var(--dev-border)] bg-black/20 p-2 text-sm"
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          maxLength={2000}
          required={chosen?.requires_note}
        />
      </label>
      {chosen?.category === "opt_out" ? (
        <p className="text-xs text-amber-300 md:col-span-2">
          Saving this marks the contact as do-not-contact in the CRM.
        </p>
      ) : null}
      {err ? (
        <p role="alert" className="text-xs text-red-300 md:col-span-2">
          {err}
        </p>
      ) : null}
      <div className="md:col-span-2">
        <Button
          type="submit"
          tone="shell"
          leadingIcon={<Save size={14} />}
          loading={busy}
          disabledReason={code ? undefined : "Choose an outcome."}
        >
          Save wrap-up
        </Button>
      </div>
    </form>
  );
}

function TransferDialog({
  open,
  mode,
  onClose,
  callId,
  queues,
  onDone,
}: {
  open: boolean;
  mode: "blind" | "consult";
  onClose: () => void;
  callId: string;
  queues: CcWorkspace["queues"];
  onDone: () => void;
}) {
  const { tid, cc } = useCallCenterApi();
  const teams = useCcResource(open && tid ? `cc-teams:${tid}` : null, (signal) =>
    cc!.teams({ signal }),
  );
  const [type, setType] = useState(mode === "consult" ? "agent" : "queue");
  const [ref, setRef] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const agents = useMemo(() => {
    const m = new Map<string, string>();
    for (const t of teams.data?.items ?? [])
      for (const a of t.members) if (a.enabled) m.set(a.user_id, a.name);
    return [...m].map(([value, label]) => ({ value, label }));
  }, [teams.data]);
  const options =
    type === "queue"
      ? queues.map((q) => ({ value: q.id, label: q.name }))
      : type === "agent"
        ? agents
        : [];
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={mode === "consult" ? "Consult before transferring" : "Blind transfer"}
      description={
        mode === "consult"
          ? "The customer goes on hold while you talk to them. Then complete the transfer, join everyone (3-way), or cancel."
          : "The caller is moved right away and you leave the call."
      }
      footer={
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button
            loading={busy}
            disabledReason={ref ? undefined : "Choose where to transfer."}
            onClick={() => {
              if (!cc) return;
              setBusy(true);
              setErr(null);
              (mode === "consult"
                ? cc.consult(callId, { action: "start", target_type: type, target_ref: ref })
                : cc.transfer(callId, { target_type: type, target_ref: ref })
              )
                .then(() => {
                  onClose();
                  onDone();
                })
                .catch((x: unknown) => setErr(describeError(x)))
                .finally(() => setBusy(false));
            }}
          >
            Transfer
          </Button>
        </div>
      }
    >
      <div className="flex flex-col gap-3">
        <Select
          label="Transfer to"
          value={type}
          onChange={(e) => {
            setType(e.target.value);
            setRef("");
          }}
          options={[
            ...(mode === "blind" ? [{ value: "queue", label: "A queue" }] : []),
            { value: "agent", label: "An agent" },
            { value: "number", label: "A phone number" },
          ]}
        />
        {type === "number" ? (
          <Input
            label="Number (+country code)"
            value={ref}
            onChange={(e) => setRef(e.target.value)}
          />
        ) : (
          <Select
            label={type === "queue" ? "Queue" : "Agent"}
            value={ref}
            onChange={(e) => setRef(e.target.value)}
            options={[{ value: "", label: "Choose…" }, ...options]}
          />
        )}
        {err ? <FormAlert tone="error">{err}</FormAlert> : null}
      </div>
    </Dialog>
  );
}

function QueuesStrip({ data }: { data: CcWorkspace }) {
  if (!data.queues.length) return null;
  return (
    <section aria-label="My queues" className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
      {data.queues.map((q) => (
        <div
          key={q.id}
          className="rounded-[var(--radius-md)] border border-panel-border bg-panel-surface p-3"
        >
          <div className="flex items-center justify-between gap-2">
            <span className="font-semibold">{q.name}</span>
            <Badge tone={q.paused ? "warning" : q.open_now ? "success" : "neutral"}>
              {q.paused ? "Paused" : q.open_now ? "Open" : "Closed"}
            </Badge>
          </div>
          <p className="mt-1 text-sm">
            {q.waiting ?? 0} waiting · longest {fmtSeconds(q.longest_wait_s ?? 0)}
          </p>
        </div>
      ))}
    </section>
  );
}

function DialOut({ disabled, onDone }: { disabled: boolean; onDone: () => Promise<void> }) {
  const { tid, cc } = useCallCenterApi();
  const cfg = useCcResource(tid ? `cc-dialer-config:${tid}` : null, (signal) =>
    api.dialer(tid!).config({ signal }),
  );
  const [to, setTo] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const c = cfg.data;
  const provider =
    c?.providers.find((p) => p.id === c.default_provider_id && p.usable) ??
    c?.providers.find((p) => p.usable);
  const number =
    provider?.numbers.find((n) => n.id === c?.default_number_id && n.usable) ??
    provider?.numbers.find((n) => n.usable);
  const channel = c?.default_channel;
  const reason = disabled
    ? "Finish your current call first."
    : !provider || !number
      ? "No usable provider or caller number. Check Telephony."
      : !channel
        ? "Set your bridge phone or softphone in the dialer first."
        : !to.trim()
          ? "Enter a number."
          : undefined;
  return (
    <form
      aria-label="Call out"
      className="flex flex-wrap items-end gap-2 rounded-[var(--radius-md)] border border-panel-border bg-panel-surface p-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (reason || !cc || !provider || !number || !channel) return;
        setBusy(true);
        setErr(null);
        cc.callOut({
          channel,
          provider_id: provider.id,
          from_number_id: number.id,
          to: to.trim(),
          idempotency_key: `cc-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`,
        })
          .then(() => onDone())
          .catch((x: unknown) => setErr(describeError(x)))
          .finally(() => setBusy(false));
      }}
    >
      <div className="min-w-56 flex-1">
        <Input
          label="Call a number"
          value={to}
          onChange={(e) => setTo(e.target.value)}
          placeholder="+91…"
          maxLength={40}
        />
      </div>
      <Button
        type="submit"
        variant="bronze"
        leadingIcon={<Phone size={14} />}
        loading={busy}
        disabledReason={reason}
      >
        Call
      </Button>
      {err ? (
        <p role="alert" className="w-full text-sm text-red-600 dark:text-red-300">
          {err}
        </p>
      ) : null}
    </form>
  );
}
