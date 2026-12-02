"use client";

import { Cpu } from "lucide-react";
import Link from "next/link";

import { Badge, StatusIndicator } from "@/components/ui";
import { HEALTH_LABEL, HEALTH_LED } from "@/features/dashboard/health-status";
import type { HealthItem, SystemHealth } from "@/lib/api/contracts";
import { cn } from "@/lib/utilities/cn";

import { DeskPhone } from "./desk-phone";

/** Rack LEDs, in order, mapped to system-health keys from the API. */
const LEDS = [
  { key: "api", led: "API" },
  { key: "database", led: "DB" },
  { key: "text_to_speech", led: "TTS" },
  { key: "speech_to_text", led: "STT" },
  { key: "ai_brain", led: "LLM" },
  { key: "telephony", led: "TEL" },
] as const;
const ENGINE_KEYS = [
  "telephony",
  "voice_engine",
  "speech_to_text",
  "text_to_speech",
  "ai_brain",
  "call_queue",
];

function byKey(health: SystemHealth | null, key: string): HealthItem | undefined {
  return health?.items.find((i) => i.key === key);
}

/** Whole-engine state from the real voice-engine and telephony checks (never assumed). */
function engineState(health: SystemHealth | null): {
  label: string;
  screen: string;
  led: "online" | "idle" | "planned" | "checking";
  tone: "success" | "info" | "planned";
} {
  if (!health) return { label: "Checking", screen: "CHECKING", led: "checking", tone: "info" };
  const voice = byKey(health, "voice_engine");
  const tel = byKey(health, "telephony");
  if (voice?.status === "operational" && tel?.status === "operational")
    return { label: "Ready", screen: "READY", led: "online", tone: "success" };
  if (!voice || voice.status === "not_configured")
    return { label: "Not configured", screen: "NOT CONFIGURED", led: "planned", tone: "planned" };
  return { label: "Not verified", screen: "NOT VERIFIED", led: "idle", tone: "info" };
}

function ledTone(item: HealthItem | undefined): {
  on: boolean;
  tone: "success" | "warning" | "danger";
} {
  switch (item?.status) {
    case "operational":
      return { on: true, tone: "success" };
    case "degraded":
    case "unknown":
      return { on: true, tone: "warning" };
    case "offline":
      return { on: true, tone: "danger" };
    default:
      return { on: false, tone: "success" };
  }
}

function Led({
  on,
  tone = "success",
  label,
}: {
  on: boolean;
  tone?: "success" | "warning" | "danger";
  label: string;
}) {
  const color = { success: "bg-success", warning: "bg-warning", danger: "bg-danger" }[tone];
  return (
    <span className="flex flex-col items-center gap-1">
      <span
        aria-hidden="true"
        className={cn(
          "block h-1.5 w-4 rounded-[2px] border",
          on
            ? cn(color, "border-transparent shadow-[0_0_6px_currentColor]")
            : "border-[#2a3648] bg-[#121a26]",
          on && tone === "success" && "text-success/60",
          on && tone === "warning" && "text-warning/60",
          on && tone === "danger" && "text-danger/60",
        )}
      />
      <span className="font-mono text-[8.5px] tracking-wider text-shell-muted/80">{label}</span>
    </span>
  );
}

function RackUnit({ health }: { health: SystemHealth | null }) {
  const state = engineState(health);
  return (
    <div
      className="relative w-full min-w-0 max-w-[34rem] rounded-[10px] border border-[#2c3a52] bg-gradient-to-b from-[#1c2638] via-[#121a28] to-[#0c121c] p-3 shadow-[0_1px_0_rgb(255_255_255/0.06)_inset,0_18px_40px_rgb(0_0_0/0.5)]"
      role="img"
      aria-label="Call engine rack. Indicators mirror the system health below; unlit indicators are services not connected yet."
    >
      {/* rack ears */}
      <span
        aria-hidden="true"
        className="absolute inset-y-2 -left-2 w-2 rounded-l-[4px] border border-r-0 border-[#2c3a52] bg-[#151d2b]"
      />
      <span
        aria-hidden="true"
        className="absolute inset-y-2 -right-2 w-2 rounded-r-[4px] border border-l-0 border-[#2c3a52] bg-[#151d2b]"
      />
      <div className="grid grid-cols-[1fr_1.5fr] items-stretch gap-3 @md:grid-cols-[1.1fr_1.6fr_auto]">
        <div className="flex flex-col justify-between py-1">
          <div>
            <p className="text-[13px] font-bold tracking-[0.04em] text-shell-text">KVL AI CALL</p>
            <p className="text-[10.5px] text-shell-muted">Call Engine</p>
          </div>
          <div className="mt-3 flex gap-1.5">
            {LEDS.map((l) => {
              const { on, tone } = ledTone(byKey(health, l.key));
              return <Led key={l.key} on={on} tone={tone} label={l.led} />;
            })}
          </div>
        </div>
        <div className="flex flex-col gap-2">
          <div
            aria-hidden="true"
            className="h-6 rounded-[3px] opacity-70"
            style={{
              backgroundImage: "radial-gradient(circle, #05080d 1.3px, transparent 1.6px)",
              backgroundSize: "6px 6px",
              backgroundColor: "#182131",
            }}
          />
          <div className="flex flex-1 flex-col justify-between rounded-[4px] border border-[#21324a] bg-[#071419] px-2.5 py-1.5 font-mono text-[10px] leading-tight text-[#5fb7c9] shadow-[inset_0_0_12px_rgb(0_0_0/0.6)]">
            <span className="flex flex-wrap justify-between gap-x-2">
              <span>ENGINE</span>
              <span className="text-shell-muted">{state.screen}</span>
            </span>
            <svg viewBox="0 0 160 18" className="my-1 h-4 w-full" aria-hidden="true">
              <line
                x1="0"
                y1="9"
                x2="160"
                y2="9"
                stroke="#2a5560"
                strokeWidth="1"
                strokeDasharray="2 3"
              />
            </svg>
            <span className="flex justify-between text-[9px] text-shell-muted">
              <span>NO AUDIO</span>
              <span>0 CH</span>
            </span>
          </div>
        </div>
        <div className="hidden gap-1.5 @md:flex" aria-hidden="true">
          {[0, 1, 2].map((i) => (
            <div
              key={i}
              className="flex w-5 flex-col items-center justify-between rounded-[3px] border border-[#2a3648] bg-[#0f1621] py-1.5"
            >
              <span className="block size-1.5 rounded-full bg-[#1d2735]" />
              <span className="block h-6 w-1 rounded-full bg-[#1a2331]" />
              <span className="block size-1.5 rounded-full bg-[#1d2735]" />
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export function MachinePanel({ health }: { health: SystemHealth | null }) {
  const engines = ENGINE_KEYS.map((k) => byKey(health, k)).filter((i): i is HealthItem =>
    Boolean(i),
  );
  const api = byKey(health, "api");
  const state = engineState(health);
  return (
    <section aria-labelledby="machine-title" className="kvl-metal @container">
      <div className="kvl-metal-screen relative grid gap-5 bg-[radial-gradient(120%_120%_at_20%_0%,#18263d_0%,#0d1626_45%,#080e19_100%)] p-4 sm:p-5 @3xl:grid-cols-[minmax(0,1fr)_17.5rem]">
        {/* Sized by the panel, not the window, so the rack never overlaps the engine list. */}
        <div className="@container min-w-0 overflow-hidden">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2
                id="machine-title"
                className="text-lg font-bold tracking-[0.03em] text-shell-text sm:text-xl"
              >
                AI CALLING MACHINE
              </h2>
              <p className="text-[13px] text-shell-muted">
                Automated Calling · Intelligent Conversation · Lead Conversion
              </p>
            </div>
            <Badge tone={state.tone} surface="shell">
              Engine {state.label.toLowerCase()}
            </Badge>
          </div>
          <div className="mt-4 flex items-end gap-4">
            <DeskPhone className="hidden w-40 shrink-0 @2xl:block @4xl:w-48" />
            <RackUnit health={health} />
          </div>
        </div>

        <div className="rounded-[var(--radius-md)] border border-shell-border bg-shell-bg/70 p-3">
          <div className="flex items-center justify-between gap-2 border-b border-shell-border pb-2">
            <span className="flex items-center gap-2 text-[13.5px] font-semibold">
              <Cpu size={16} aria-hidden="true" className="text-secondary" />
              Call Engine
            </span>
            <StatusIndicator
              state={state.led}
              label={state.label}
              labelClassName="text-xs text-shell-muted"
            />
          </div>
          <ul className="mt-2 space-y-1.5 text-[13px]">
            <li className="flex items-center justify-between gap-2">
              <span className="text-shell-text">Platform API</span>
              {api ? (
                <StatusIndicator
                  state={HEALTH_LED[api.status]}
                  label={HEALTH_LABEL[api.status]}
                  pulse={api.status === "operational"}
                  labelClassName="text-xs font-medium text-success"
                />
              ) : (
                <StatusIndicator
                  state="checking"
                  label="Checking"
                  labelClassName="text-xs text-info"
                />
              )}
            </li>
            {engines.map((m) => (
              <li key={m.key} className="flex items-center justify-between gap-2">
                <span className="truncate text-shell-muted" title={m.detail}>
                  {m.label}
                </span>
                {m.status === "not_configured" ? (
                  <span className="shrink-0 font-mono text-[11px] text-shell-muted/90">
                    Not configured
                  </span>
                ) : (
                  <StatusIndicator
                    state={HEALTH_LED[m.status]}
                    label={HEALTH_LABEL[m.status]}
                    labelClassName="text-xs"
                  />
                )}
              </li>
            ))}
          </ul>
          <p className="mt-3 border-t border-shell-border pt-2 text-[11.5px] leading-snug text-shell-muted">
            Live from the system-health API.{" "}
            <Link href="/voice" className="font-medium text-secondary hover:underline">
              Set up and run live checks
            </Link>
          </p>
        </div>
      </div>
    </section>
  );
}
