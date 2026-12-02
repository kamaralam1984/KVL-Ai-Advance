"use client";

import {
  Grid3x3,
  Headphones,
  Mic,
  MicOff,
  Pause,
  PhoneOff,
  RefreshCw,
  Smartphone,
  Wifi,
  WifiOff,
} from "lucide-react";
import { useEffect, useState } from "react";

import { Badge, Button } from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { relativeTime } from "@/features/dashboard/format";
import type { DialerCallDetail } from "@/lib/api/contracts";
import { cn } from "@/lib/utilities/cn";

import { Keypad } from "./keypad";
import { ShellSelect } from "./shell-select";
import {
  AGENT_LEG_LABEL,
  CALL_STATUS_LABEL,
  CALL_STATUS_TONE,
  CHANNEL_LABEL,
  elapsedSeconds,
  formatDuration,
} from "./labels";
import type { Softphone } from "./use-softphone";

const STATE_DOT: Record<string, string> = {
  info: "bg-info",
  success: "bg-success",
  warning: "bg-warning",
  danger: "bg-danger",
  neutral: "bg-idle",
};

function useTick(active: boolean) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [active]);
  return now;
}

/** Focused panel for the agent's current call. Status, timer and controls come only from
 * the API (provider events) and, for the softphone, from SDK events. */
export function ActiveCall({
  detail,
  softphone,
  onHangup,
  onReconcile,
  busy,
  error,
  lastSync,
  live,
}: {
  detail: DialerCallDetail;
  softphone: Softphone;
  onHangup: () => void;
  onReconcile: () => void;
  busy: "hangup" | "reconcile" | null;
  error: string | null;
  lastSync: number | null;
  live: boolean;
}) {
  const c = detail.call;
  const tone = CALL_STATUS_TONE[c.status] ?? "neutral";
  const now = useTick(!c.terminal);
  const elapsed = elapsedSeconds(c, now);
  const isSoft = c.channel === "softphone";
  const isBridge = c.channel === "phone_bridge";
  const softLive = isSoft && softphone.state === "connected";
  const [tones, setTones] = useState(false);
  const title = detail.lead?.name ?? c.lead_name ?? c.destination;

  const hangupReason = !detail.can_hangup
    ? c.terminal
      ? "The call has ended."
      : "Hanging up needs the hang-up permission and provider support."
    : undefined;

  return (
    <div className="flex flex-col gap-4" aria-label="Current call">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="truncate text-lg font-semibold text-shell-text">{title}</p>
          {title !== c.destination ? (
            <p className="font-mono text-sm text-shell-muted tabular-nums">{c.destination}</p>
          ) : null}
          <p className="mt-1 text-xs text-shell-muted">
            {CHANNEL_LABEL[c.channel] ?? c.channel} · from {c.from_number ?? "—"}
            {detail.provider_name ? ` · ${detail.provider_name}` : ""}
          </p>
        </div>
        <Badge tone={tone} surface="shell">
          {CALL_STATUS_LABEL[c.status] ?? c.status}
        </Badge>
      </div>

      <div
        className="flex items-center justify-between rounded-[var(--radius-md)] border border-shell-border bg-shell-bg px-4 py-3"
        role="status"
        aria-live="polite"
      >
        <div className="flex items-center gap-2.5">
          <span
            aria-hidden="true"
            className={cn(
              "size-2.5 rounded-full",
              STATE_DOT[tone],
              !c.terminal && "motion-safe:animate-[var(--animate-led-pulse)]",
            )}
          />
          <span className="text-sm text-shell-text">
            {c.terminal
              ? (c.error_message ?? "Call ended.")
              : c.status === "unknown"
                ? "The provider hasn't confirmed this call. Check its status."
                : ((c.agent_leg_status && !c.answered_at && isBridge
                    ? AGENT_LEG_LABEL[c.agent_leg_status]
                    : null) ??
                  CALL_STATUS_LABEL[c.status] ??
                  c.status)}
          </span>
        </div>
        <span
          className="font-mono text-2xl tabular-nums text-shell-text"
          title={
            elapsed == null
              ? "Starts when the provider reports the customer answered."
              : "Timed from the provider's answer event."
          }
        >
          {elapsed == null ? "--:--" : formatDuration(elapsed)}
        </span>
      </div>

      {isBridge && !c.terminal ? (
        <p className="flex items-start gap-2 text-xs text-shell-muted">
          <Smartphone size={14} aria-hidden="true" className="mt-0.5 shrink-0" />
          Talk on your phone. Use your phone for mute, hold and keypad tones.
        </p>
      ) : null}

      <div className="grid grid-cols-3 gap-2" role="group" aria-label="Call controls">
        <Button
          tone="shell"
          variant="secondary"
          leadingIcon={softphone.muted ? <MicOff size={16} /> : <Mic size={16} />}
          aria-pressed={softLive ? softphone.muted : undefined}
          disabledReason={
            !isSoft
              ? "Mute on your own phone (phone bridge)."
              : !softLive
                ? "Available once the call is connected."
                : undefined
          }
          onClick={() => softphone.setMuted(!softphone.muted)}
        >
          {softphone.muted && softLive ? "Unmute" : "Mute"}
        </Button>
        <Button
          tone="shell"
          variant="secondary"
          leadingIcon={<Pause size={16} />}
          disabledReason="Hold isn't supported for manual calls yet (needs conference calling)."
        >
          Hold
        </Button>
        <Button
          tone="shell"
          variant="secondary"
          leadingIcon={<Grid3x3 size={16} />}
          aria-expanded={softLive ? tones : undefined}
          disabledReason={
            !isSoft
              ? "Use your phone's keypad for tones (phone bridge)."
              : !softLive
                ? "Available once the call is connected."
                : undefined
          }
          onClick={() => setTones((v) => !v)}
        >
          Keypad
        </Button>
      </div>

      {softLive && tones ? (
        <Keypad
          label="Send keypad tones"
          compact
          allowPlus={false}
          onPress={(d) => softphone.sendDigits(d)}
        />
      ) : null}

      {isSoft && softphone.inputs.length + softphone.outputs.length > 0 ? (
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          {softphone.inputs.length ? (
            <ShellSelect
              label="Microphone"
              onChange={(v) => softphone.setInput(v)}
              options={softphone.inputs.map((d) => ({ value: d.id, label: d.label }))}
            />
          ) : null}
          {softphone.outputSupported && softphone.outputs.length ? (
            <ShellSelect
              label="Speaker"
              onChange={(v) => softphone.setOutput(v)}
              options={softphone.outputs.map((d) => ({ value: d.id, label: d.label }))}
            />
          ) : null}
        </div>
      ) : null}

      {softphone.error && isSoft ? <FormAlert tone="error">{softphone.error}</FormAlert> : null}
      {error ? <FormAlert tone="error">{error}</FormAlert> : null}

      <div className="flex flex-wrap items-center gap-2">
        {!c.terminal ? (
          <Button
            variant="danger"
            size="lg"
            className="flex-1"
            leadingIcon={<PhoneOff size={18} />}
            loading={busy === "hangup"}
            disabledReason={hangupReason}
            onClick={onHangup}
          >
            Hang up
          </Button>
        ) : null}
        <Button
          tone="shell"
          variant="ghost"
          size={c.terminal ? "md" : "lg"}
          leadingIcon={<RefreshCw size={16} />}
          loading={busy === "reconcile"}
          onClick={onReconcile}
        >
          Check status
        </Button>
      </div>

      <div className="flex items-center justify-between text-[11px] text-shell-muted">
        <span className="flex items-center gap-1.5">
          {live ? <Wifi size={12} aria-hidden="true" /> : <WifiOff size={12} aria-hidden="true" />}
          {live ? "Live: updates every 2 s" : "Offline: showing the last known state"}
        </span>
        {lastSync ? <span>Updated {relativeTime(new Date(lastSync).toISOString())}</span> : null}
      </div>

      {detail.events.length ? (
        <details className="group text-sm">
          <summary className="flex cursor-pointer items-center gap-1.5 text-xs font-medium text-shell-muted hover:text-shell-text">
            <Headphones size={13} aria-hidden="true" /> Call timeline ({detail.events.length})
          </summary>
          <ol className="mt-2 flex flex-col gap-1 border-l border-shell-border pl-3">
            {detail.events.map((e) => (
              <li
                key={e.id}
                className={cn("text-xs", e.applied ? "text-shell-text" : "text-shell-muted")}
              >
                <span className="font-mono tabular-nums text-shell-muted">
                  {new Date(e.event_timestamp ?? e.received_at).toLocaleTimeString()}
                </span>{" "}
                {e.event_type === "call.agent_leg"
                  ? `Your leg: ${e.provider_status ?? ""}`
                  : (CALL_STATUS_LABEL[e.status ?? ""] ?? e.event_type)}
                {!e.applied ? " (late, not applied)" : ""}
              </li>
            ))}
          </ol>
        </details>
      ) : null}
    </div>
  );
}
