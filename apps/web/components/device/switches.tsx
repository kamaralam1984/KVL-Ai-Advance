"use client";

/**
 * Machine-panel switches in polished gold (the KVL device look). Every one is a real,
 * accessible control: lever/rocker toggles are role="switch", push buttons are buttons
 * (aria-pressed when latching), the selector is a radiogroup, and the emergency stop is
 * a button that latches. No switch changes anything by itself: the caller applies the
 * state for real (same rule as the knob).
 */

import { useId, type KeyboardEvent, type ReactNode } from "react";

import { useDisabledReason } from "@/components/ui/disabled-reason";

import { ENGRAVE, GOLD_BRUSHED, GOLD_PLATE, GOLD_RING, SCREW } from "./metal";

type Common = { label: string; disabled?: boolean; disabledReason?: string; hideLabel?: boolean };

function Caption({ id, label, hide }: { id: string; label: string; hide?: boolean }) {
  return (
    <span
      id={id}
      className={
        hide ? "sr-only" : "text-xs font-semibold tracking-wide text-[var(--dev-text,inherit)]"
      }
    >
      {label}
    </span>
  );
}

/** Lever toggle switch on a gold plate (ON at the top, OFF at the bottom). */
export function ToggleLever({
  label,
  checked,
  onCheckedChange,
  disabled,
  disabledReason,
  hideLabel,
}: Common & {
  checked: boolean;
  onCheckedChange: (v: boolean) => void;
}) {
  const id = useId();
  const off = Boolean(disabled || disabledReason);
  const reason = useDisabledReason(disabledReason);
  return (
    <div className="inline-flex flex-col items-center gap-1">
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-labelledby={`${id}-l`}
        aria-describedby={reason.describedBy}
        disabled={off}
        title={disabledReason}
        onClick={() => onCheckedChange(!checked)}
        className="kvl-gold-sheen relative h-[92px] w-[62px] rounded-[10px] outline-none focus-visible:ring-2 focus-visible:ring-[#f3c64d] focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-55"
        style={{
          background: GOLD_BRUSHED,
          boxShadow:
            "inset 0 1px 0 rgba(255,255,255,.6), inset 0 -2px 3px rgba(0,0,0,.35), 0 4px 10px rgba(0,0,0,.45)",
        }}
      >
        <span aria-hidden className="absolute top-1 left-1" style={SCREW} />
        <span aria-hidden className="absolute top-1 right-1" style={SCREW} />
        <span aria-hidden className="absolute bottom-1 left-1" style={SCREW} />
        <span aria-hidden className="absolute right-1 bottom-1" style={SCREW} />
        <span
          aria-hidden
          className="absolute top-2 left-1/2 -translate-x-1/2 rounded px-1 text-[10px]"
          style={{
            ...ENGRAVE,
            background: checked ? "#1f9d55" : "rgba(42,26,2,.15)",
            color: checked ? "#eafff2" : ENGRAVE.color,
          }}
        >
          ON
        </span>
        <span
          aria-hidden
          className="absolute bottom-2 left-1/2 -translate-x-1/2 rounded px-1 text-[10px]"
          style={{
            ...ENGRAVE,
            background: !checked ? "#2a1a02" : "rgba(42,26,2,.15)",
            color: !checked ? "#fff4c2" : ENGRAVE.color,
          }}
        >
          OFF
        </span>
        {/* bushing + lever */}
        <span
          aria-hidden
          className="absolute top-1/2 left-1/2 size-[22px] -translate-x-1/2 -translate-y-1/2 rounded-full"
          style={{ background: GOLD_RING, boxShadow: "0 1px 3px rgba(0,0,0,.6)" }}
        />
        <span
          aria-hidden
          className="absolute top-1/2 left-1/2 h-[30px] w-[8px] -translate-x-1/2 rounded-full transition-transform duration-200"
          style={{
            background: "linear-gradient(90deg, #8a5a0c, #fff4c2, #c48a1c)",
            transformOrigin: "50% 0%",
            transform: checked
              ? "translate(-50%, 0) rotate(180deg)"
              : "translate(-50%, 0) rotate(0deg)",
            boxShadow: "0 2px 4px rgba(0,0,0,.5)",
          }}
        />
      </button>
      <Caption id={`${id}-l`} label={label} hide={hideLabel} />
      {reason.node}
    </div>
  );
}

/** Rocker (see-saw) switch: I / O. */
export function RockerSwitch({
  label,
  checked,
  onCheckedChange,
  disabled,
  disabledReason,
  hideLabel,
}: Common & {
  checked: boolean;
  onCheckedChange: (v: boolean) => void;
}) {
  const id = useId();
  const reason = useDisabledReason(disabledReason);
  return (
    <div className="inline-flex flex-col items-center gap-1">
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-labelledby={`${id}-l`}
        aria-describedby={reason.describedBy}
        disabled={Boolean(disabled || disabledReason)}
        title={disabledReason}
        onClick={() => onCheckedChange(!checked)}
        className="kvl-gold-sheen relative h-[64px] w-[48px] rounded-[8px] p-[5px] outline-none focus-visible:ring-2 focus-visible:ring-[#f3c64d] focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-55"
        style={{
          background: GOLD_PLATE,
          boxShadow: "0 3px 8px rgba(0,0,0,.45), inset 0 1px 0 rgba(255,255,255,.6)",
        }}
      >
        <span
          aria-hidden
          className="flex h-full w-full flex-col overflow-hidden rounded-[5px] transition-transform duration-150"
          style={{
            background: checked
              ? "linear-gradient(180deg, #1f9d55, #0f6b37)"
              : "linear-gradient(180deg, #b91c1c, #7f1010)",
            transform: checked
              ? "perspective(80px) rotateX(10deg)"
              : "perspective(80px) rotateX(-10deg)",
            boxShadow: "inset 0 0 0 1px rgba(0,0,0,.4)",
          }}
        >
          <span className="flex flex-1 items-center justify-center text-sm font-black text-white/90">
            I
          </span>
          <span className="flex flex-1 items-center justify-center text-sm font-black text-white/90">
            O
          </span>
        </span>
      </button>
      <Caption id={`${id}-l`} label={label} hide={hideLabel} />
      {reason.node}
    </div>
  );
}

const CAP: Record<string, [string, string]> = {
  green: ["#4ade80", "#166534"],
  red: ["#f87171", "#7f1d1d"],
  amber: ["#fcd34d", "#92400e"],
  gold: ["#fff4c2", "#8a5a0c"],
};

/** Round push button in a gold bezel. `pressed` makes it latching (aria-pressed) with a lit cap. */
export function PushButton({
  label,
  onPress,
  color = "green",
  pressed,
  disabled,
  disabledReason,
  size = 44,
  children,
  caption,
}: Common & {
  onPress: () => void;
  color?: keyof typeof CAP;
  pressed?: boolean;
  size?: number;
  children?: ReactNode;
  /** Visible engraved caption under the button (the accessible name stays `label`). */
  caption?: boolean;
}) {
  const reason = useDisabledReason(disabledReason);
  const [hi, lo] = CAP[color]!;
  const lit = pressed !== false;
  return (
    <span className="inline-flex flex-col items-center gap-1">
      <button
        type="button"
        aria-pressed={pressed}
        aria-label={label}
        aria-describedby={reason.describedBy}
        title={disabledReason ?? label}
        disabled={Boolean(disabled || disabledReason)}
        onClick={onPress}
        className="group relative rounded-full p-[4px] outline-none focus-visible:ring-2 focus-visible:ring-[#f3c64d] focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-55"
        style={{
          width: size,
          height: size,
          background: GOLD_RING,
          boxShadow: "0 3px 8px rgba(0,0,0,.5)",
        }}
      >
        <span
          aria-hidden
          className="flex h-full w-full items-center justify-center rounded-full transition-transform duration-100 group-active:scale-90"
          style={{
            background: `radial-gradient(circle at 35% 30%, ${lit ? hi : "#6b7280"}, ${lit ? lo : "#1f2937"} 80%)`,
            boxShadow: pressed
              ? `0 0 10px ${hi}, inset 0 -3px 5px rgba(0,0,0,.35)`
              : "inset 0 -3px 5px rgba(0,0,0,.35)",
          }}
        >
          {children}
        </span>
      </button>
      {caption ? (
        <span
          aria-hidden
          className="max-w-[5.5rem] text-center text-[10px] leading-tight font-bold tracking-wide uppercase"
        >
          {label}
        </span>
      ) : null}
      {reason.node}
    </span>
  );
}

/** Rotary selector (e.g. OFF / MANUAL / AUTO): a radiogroup; arrow keys move it. */
export function SelectorSwitch({
  label,
  options,
  value,
  onChange,
  disabled,
  disabledReason,
}: Common & {
  options: { value: string; label: string }[];
  value: string;
  onChange: (v: string) => void;
}) {
  const id = useId();
  const reason = useDisabledReason(disabledReason);
  const off = Boolean(disabled || disabledReason);
  const idx = Math.max(
    0,
    options.findIndex((o) => o.value === value),
  );
  const span = 90;
  const angle = options.length > 1 ? -span / 2 + (span * idx) / (options.length - 1) : 0;
  const move = (d: number) => {
    const n = Math.min(options.length - 1, Math.max(0, idx + d));
    if (n !== idx) onChange(options[n]!.value);
  };
  const onKey = (e: KeyboardEvent) => {
    if (["ArrowRight", "ArrowUp"].includes(e.key)) {
      e.preventDefault();
      move(1);
    }
    if (["ArrowLeft", "ArrowDown"].includes(e.key)) {
      e.preventDefault();
      move(-1);
    }
  };
  return (
    <div className="inline-flex flex-col items-center gap-1">
      <div
        role="radiogroup"
        aria-labelledby={`${id}-l`}
        aria-describedby={reason.describedBy}
        aria-disabled={off || undefined}
        className="kvl-gold-sheen relative rounded-[10px] px-3 pt-1.5 pb-2"
        style={{
          background: GOLD_BRUSHED,
          boxShadow: "0 4px 10px rgba(0,0,0,.45), inset 0 1px 0 rgba(255,255,255,.6)",
          opacity: off ? 0.55 : 1,
        }}
      >
        <div className="flex justify-between gap-2">
          {options.map((o, k) => (
            <button
              key={o.value}
              type="button"
              role="radio"
              aria-checked={k === idx}
              tabIndex={k === idx ? 0 : -1}
              disabled={off}
              onKeyDown={onKey}
              onClick={() => onChange(o.value)}
              className="rounded px-1 text-[10px] uppercase outline-none focus-visible:ring-2 focus-visible:ring-[#2a1a02]"
              style={{
                ...ENGRAVE,
                background: k === idx ? "rgba(42,26,2,.85)" : "transparent",
                color: k === idx ? "#fff4c2" : ENGRAVE.color,
              }}
            >
              {o.label}
            </button>
          ))}
        </div>
        <span
          aria-hidden
          className="mx-auto mt-1 block size-[38px] rounded-full transition-transform duration-200"
          style={{
            background: "radial-gradient(circle at 40% 35%, #3b2a0a, #120c02 75%)",
            boxShadow: "0 0 0 3px #c48a1c, 0 2px 6px rgba(0,0,0,.6)",
            transform: `rotate(${angle}deg)`,
          }}
        >
          <span
            className="mx-auto block h-[16px] w-[5px] rounded-full"
            style={{ background: "linear-gradient(#fff4c2, #f3c64d)", marginTop: 3 }}
          />
        </span>
      </div>
      <Caption id={`${id}-l`} label={label} />
      {reason.node}
    </div>
  );
}

/** Emergency stop: red mushroom on a yellow collar in a gold bezel. Latches when `engaged`. */
export function EmergencyStop({
  label,
  engaged,
  onPress,
  disabled,
  disabledReason,
}: Common & { engaged: boolean; onPress: () => void }) {
  const reason = useDisabledReason(disabledReason);
  return (
    <span className="inline-flex flex-col items-center gap-1">
      <button
        type="button"
        aria-pressed={engaged}
        aria-label={label}
        aria-describedby={reason.describedBy}
        title={disabledReason ?? label}
        disabled={Boolean(disabled || disabledReason)}
        onClick={onPress}
        className="group relative size-[84px] rounded-full p-[5px] outline-none focus-visible:ring-2 focus-visible:ring-[#f3c64d] focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-55"
        style={{ background: GOLD_RING, boxShadow: "0 4px 12px rgba(0,0,0,.55)" }}
      >
        <span
          aria-hidden
          className="flex h-full w-full items-center justify-center rounded-full"
          style={{ background: "radial-gradient(circle, #facc15 55%, #a16207 100%)" }}
        >
          <span
            className="block size-[54px] rounded-full transition-transform duration-100 group-active:scale-90"
            style={{
              background: "radial-gradient(circle at 35% 28%, #fca5a5, #dc2626 45%, #7f1d1d 90%)",
              transform: engaged ? "scale(.9)" : "scale(1)",
              boxShadow: engaged
                ? "0 0 14px #ef4444, inset 0 -4px 6px rgba(0,0,0,.4)"
                : "0 4px 6px rgba(0,0,0,.5), inset 0 -4px 6px rgba(0,0,0,.4)",
            }}
          />
        </span>
      </button>
      <span className="text-[11px] font-extrabold tracking-[0.18em] uppercase">
        {engaged ? "Stopped" : "Emergency stop"}
      </span>
      {reason.node}
    </span>
  );
}
