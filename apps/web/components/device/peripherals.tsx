"use client";

/**
 * Industrial panel peripherals in the gold machine look: indicator lamps, a tower signal
 * light, 7-segment displays, an LCD meter, a fader and a safety key switch. Displays only
 * show the values they are given (never invented); controls are real, accessible inputs.
 */

import { useId, type KeyboardEvent, type PointerEvent } from "react";

import { useDisabledReason } from "@/components/ui/disabled-reason";

import { GOLD_BRUSHED, GOLD_RING, SCREW } from "./metal";

export type LampColor = "red" | "green" | "amber" | "blue" | "white";
const LENS: Record<LampColor, [string, string, string]> = {
  red: ["#fecaca", "#ef4444", "#7f1d1d"],
  green: ["#bbf7d0", "#22c55e", "#14532d"],
  amber: ["#fde68a", "#f59e0b", "#78350f"],
  blue: ["#bfdbfe", "#3b82f6", "#1e3a8a"],
  white: ["#ffffff", "#e5e7eb", "#6b7280"],
};

/** Dome indicator lamp in a gold bezel. `on` lights it; the label says what it means. */
export function IndicatorLamp({
  color,
  on,
  label,
  size = 30,
  blink,
}: {
  color: LampColor;
  on: boolean;
  label: string;
  size?: number;
  blink?: boolean;
}) {
  const [hi, mid, lo] = LENS[color];
  return (
    <span
      className="inline-flex flex-col items-center gap-1"
      role="img"
      aria-label={`${label}: ${on ? "on" : "off"}`}
    >
      <span
        className="rounded-full p-[3px]"
        style={{
          width: size,
          height: size,
          background: GOLD_RING,
          boxShadow: "0 2px 5px rgba(0,0,0,.55)",
        }}
      >
        <span
          className={`block h-full w-full rounded-full ${on && blink ? "animate-pulse" : ""}`}
          style={{
            background: on
              ? `radial-gradient(circle at 35% 30%, ${hi}, ${mid} 45%, ${lo} 100%)`
              : `radial-gradient(circle at 35% 30%, #4b5563, ${lo} 70%, #0b0d11)`,
            boxShadow: on
              ? `0 0 ${size / 2}px ${mid}, inset 0 -2px 4px rgba(0,0,0,.35)`
              : "inset 0 -2px 4px rgba(0,0,0,.5)",
            opacity: on ? 1 : 0.55,
          }}
        />
      </span>
      <span className="max-w-[6rem] text-center text-[10px] leading-tight font-bold tracking-wide uppercase">
        {label}
      </span>
    </span>
  );
}

/** Tower signal light (stack light): red / amber / green (/ blue) segments. */
export function TowerLight({
  red,
  amber,
  green,
  blue,
  label,
}: {
  red?: boolean;
  amber?: boolean;
  green?: boolean;
  blue?: boolean;
  label: string;
}) {
  const segs: [LampColor, boolean | undefined, string][] = [
    ["red", red, "alarm"],
    ["amber", amber, "warning"],
    ["green", green, "running"],
    ...(blue !== undefined
      ? ([["blue", blue, "attention"]] as [LampColor, boolean, string][])
      : []),
  ];
  const state =
    segs
      .filter(([, on]) => on)
      .map(([, , m]) => m)
      .join(", ") || "off";
  return (
    <span
      className="inline-flex flex-col items-center gap-1"
      role="img"
      aria-label={`${label}: ${state}`}
    >
      <span className="flex flex-col items-center">
        <span className="h-[8px] w-[26px] rounded-t-[4px]" style={{ background: GOLD_BRUSHED }} />
        {segs.map(([c, on], i) => {
          const [hi, mid, lo] = LENS[c];
          return (
            <span
              key={i}
              className="block h-[22px] w-[24px] border-y border-black/40"
              style={{
                background: on
                  ? `linear-gradient(90deg, ${lo}, ${mid} 40%, ${hi} 55%, ${mid} 70%, ${lo})`
                  : `linear-gradient(90deg, #111, ${lo} 50%, #111)`,
                boxShadow: on ? `0 0 12px ${mid}` : "none",
                opacity: on ? 1 : 0.5,
              }}
            />
          );
        })}
        <span className="h-[10px] w-[30px] rounded-b-[3px]" style={{ background: GOLD_BRUSHED }} />
        <span
          className="h-[10px] w-[8px]"
          style={{ background: "linear-gradient(90deg,#8a5a0c,#f3c64d,#8a5a0c)" }}
        />
      </span>
      <span className="text-[10px] font-bold tracking-wide uppercase">{label}</span>
    </span>
  );
}

// a b c d e f g
const SEG: Record<string, string> = {
  "0": "1111110",
  "1": "0110000",
  "2": "1101101",
  "3": "1111001",
  "4": "0110011",
  "5": "1011011",
  "6": "1011111",
  "7": "1110000",
  "8": "1111111",
  "9": "1111011",
  "-": "0000001",
  " ": "0000000",
  E: "1001111",
  r: "0000101",
  o: "0011101",
  n: "0010101",
  A: "1110111",
  P: "1100111",
  L: "0001110",
  H: "0110111",
  C: "1001110",
  F: "1000111",
  U: "0111110",
  t: "0001111",
  d: "0111101",
};

function Digit({ ch, dot, color }: { ch: string; dot: boolean; color: string }) {
  const s = SEG[ch] ?? SEG[" "]!;
  const on = (i: number) => s[i] === "1";
  const seg = (i: number) => ({
    fill: on(i) ? color : "rgba(255,255,255,.05)",
    filter: on(i) ? `drop-shadow(0 0 3px ${color})` : "none",
  });
  return (
    <svg viewBox="0 0 24 40" width="0.62em" height="1em" aria-hidden>
      <polygon points="5,2 19,2 17,5 7,5" style={seg(0)} />
      <polygon points="20,3 22,5 21,18 18,16 19,6" style={seg(1)} />
      <polygon points="21,22 20,35 18,37 17,24 18,21" style={seg(2)} />
      <polygon points="5,38 19,38 17,35 7,35" style={seg(3)} />
      <polygon points="3,21 6,24 5,34 3,37 2,35" style={seg(4)} />
      <polygon points="4,3 6,5 5,16 2,18 3,5" style={seg(5)} />
      <polygon points="5,20 7,18 17,18 19,20 17,22 7,22" style={seg(6)} />
      {dot ? <circle cx="23" cy="37" r="1.6" fill={color} /> : null}
    </svg>
  );
}

/** 7-segment display showing a real value (null → dashes, never a made-up number). */
export function SevenSegment({
  value,
  label,
  unit,
  digits = 5,
  color = "#ff3b30",
  size = 34,
}: {
  value: number | string | null;
  label: string;
  unit?: string;
  digits?: number;
  color?: string;
  size?: number;
}) {
  const raw =
    value === null || value === undefined || value === ""
      ? "-".repeat(Math.min(digits, 3))
      : String(value);
  const chars: { ch: string; dot: boolean }[] = [];
  for (const c of raw) {
    if (c === "." && chars.length) chars[chars.length - 1]!.dot = true;
    else chars.push({ ch: c, dot: false });
  }
  const shown =
    chars.length > digits
      ? chars.slice(-digits)
      : [...Array(digits - chars.length).fill({ ch: " ", dot: false }), ...chars];
  return (
    <span
      className="inline-flex flex-col gap-1"
      role="img"
      aria-label={`${label}: ${value === null || value === undefined ? "no data" : `${raw}${unit ? ` ${unit}` : ""}`}`}
    >
      <span
        className="kvl-gold-sheen relative inline-flex items-center gap-1 rounded-[8px] p-[4px]"
        style={{ background: GOLD_BRUSHED, boxShadow: "0 3px 8px rgba(0,0,0,.5)" }}
      >
        <span
          className="inline-flex items-end gap-[2px] rounded-[5px] px-2 py-1"
          style={{
            background: "linear-gradient(180deg,#120404,#050101)",
            fontSize: size,
            lineHeight: 1,
            boxShadow: "inset 0 2px 6px rgba(0,0,0,.9)",
          }}
        >
          {shown.map((c, i) => (
            <Digit key={i} ch={c.ch} dot={c.dot} color={color} />
          ))}
          {unit ? (
            <span className="ml-1 self-end text-[11px] font-bold" style={{ color }}>
              {unit}
            </span>
          ) : null}
        </span>
      </span>
      <span className="text-[10px] font-bold tracking-wider uppercase">{label}</span>
    </span>
  );
}

/** Backlit LCD meter (green 16x2 style): label line + value line. */
export function LcdMeter({
  label,
  value,
  unit,
  sub,
}: {
  label: string;
  value: string | number | null;
  unit?: string;
  sub?: string;
}) {
  return (
    <span
      className="inline-flex rounded-[8px] p-[4px]"
      style={{ background: GOLD_BRUSHED, boxShadow: "0 3px 8px rgba(0,0,0,.5)" }}
    >
      <span
        className="flex min-w-[9rem] flex-col rounded-[4px] px-2 py-1 font-mono"
        style={{
          background: "linear-gradient(180deg,#9fd36b,#7fb84a)",
          color: "#1b2d0b",
          boxShadow: "inset 0 2px 5px rgba(0,0,0,.45)",
        }}
      >
        <span className="truncate text-[11px] font-bold uppercase">{label}</span>
        <span className="text-lg leading-tight font-bold tabular-nums">
          {value === null || value === undefined ? "--" : value}
          {unit ? <span className="ml-1 text-xs">{unit}</span> : null}
        </span>
        {sub ? <span className="truncate text-[10px]">{sub}</span> : null}
      </span>
    </span>
  );
}

/** Linear fader (role="slider"), gold cap on a steel slot. */
export function Fader({
  label,
  value,
  min,
  max,
  step = 1,
  onChange,
  format = (v) => String(v),
  disabled,
  vertical = true,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step?: number;
  onChange: (v: number) => void;
  format?: (v: number) => string;
  disabled?: boolean;
  vertical?: boolean;
}) {
  const id = useId();
  const frac = (value - min) / (max - min || 1);
  const set = (v: number) => {
    const n = Math.min(max, Math.max(min, Math.round((v - min) / step) * step + min));
    if (!disabled && n !== value) onChange(n);
  };
  const onKey = (e: KeyboardEvent) => {
    const k: Record<string, number> = {
      ArrowUp: step,
      ArrowRight: step,
      ArrowDown: -step,
      ArrowLeft: -step,
      PageUp: step * 10,
      PageDown: -step * 10,
    };
    if (e.key in k) {
      e.preventDefault();
      set(value + k[e.key]!);
    }
    if (e.key === "Home") {
      e.preventDefault();
      set(min);
    }
    if (e.key === "End") {
      e.preventDefault();
      set(max);
    }
  };
  const onPointer = (e: PointerEvent<HTMLDivElement>) => {
    if (disabled || (e.type === "pointermove" && e.buttons !== 1)) return;
    const r = e.currentTarget.getBoundingClientRect();
    const f = vertical ? 1 - (e.clientY - r.top) / r.height : (e.clientX - r.left) / r.width;
    set(min + Math.min(1, Math.max(0, f)) * (max - min));
  };
  const len = 120;
  return (
    <span className="inline-flex flex-col items-center gap-1">
      <div
        role="slider"
        tabIndex={disabled ? -1 : 0}
        aria-labelledby={`${id}-l`}
        aria-valuemin={min}
        aria-valuemax={max}
        aria-valuenow={value}
        aria-valuetext={format(value)}
        aria-orientation={vertical ? "vertical" : "horizontal"}
        aria-disabled={disabled || undefined}
        onKeyDown={onKey}
        onPointerDown={onPointer}
        onPointerMove={onPointer}
        className="relative touch-none rounded-[6px] outline-none focus-visible:ring-2 focus-visible:ring-[#f3c64d]"
        style={{
          width: vertical ? 40 : len,
          height: vertical ? len : 40,
          opacity: disabled ? 0.55 : 1,
          cursor: disabled ? "not-allowed" : "pointer",
        }}
      >
        <span
          aria-hidden
          className="absolute rounded-full"
          style={
            vertical
              ? { left: 17, top: 6, bottom: 6, width: 6 }
              : { top: 17, left: 6, right: 6, height: 6 }
          }
        >
          <span
            className="block h-full w-full rounded-full"
            style={{
              background: "linear-gradient(90deg,#050608,#2b2f39)",
              boxShadow: "inset 0 1px 3px rgba(0,0,0,.8)",
            }}
          />
        </span>
        <span
          aria-hidden
          className="kvl-gold-sheen absolute rounded-[4px]"
          style={{
            background: GOLD_BRUSHED,
            boxShadow: "0 2px 5px rgba(0,0,0,.6), inset 0 1px 0 rgba(255,255,255,.7)",
            ...(vertical
              ? {
                  left: 4,
                  width: 32,
                  height: 16,
                  top: `calc(${(1 - frac) * 100}% - ${(1 - frac) * 16}px)`,
                }
              : { top: 4, height: 32, width: 16, left: `calc(${frac * 100}% - ${frac * 16}px)` }),
          }}
        >
          <span className="absolute inset-x-1 top-1/2 h-[2px] -translate-y-1/2 bg-[#2a1a02]/60" />
        </span>
      </div>
      <span id={`${id}-l`} className="text-[10px] font-bold tracking-wide uppercase">
        {label}
      </span>
      <span className="font-mono text-[11px] tabular-nums">{format(value)}</span>
    </span>
  );
}

/** Safety key switch: turn the key to arm a dangerous control (role="switch"). */
export function KeySwitch({
  label,
  armed,
  onArmedChange,
  disabled,
  disabledReason,
}: {
  label: string;
  armed: boolean;
  onArmedChange: (v: boolean) => void;
  disabled?: boolean;
  disabledReason?: string;
}) {
  const id = useId();
  const reason = useDisabledReason(disabledReason);
  return (
    <span className="inline-flex flex-col items-center gap-1">
      <button
        type="button"
        role="switch"
        aria-checked={armed}
        aria-labelledby={`${id}-l`}
        aria-describedby={reason.describedBy}
        disabled={Boolean(disabled || disabledReason)}
        title={disabledReason}
        onClick={() => onArmedChange(!armed)}
        className="kvl-gold-sheen relative size-[64px] rounded-[10px] outline-none focus-visible:ring-2 focus-visible:ring-[#f3c64d] focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-55"
        style={{ background: GOLD_BRUSHED, boxShadow: "0 3px 8px rgba(0,0,0,.5)" }}
      >
        <span aria-hidden className="absolute top-1 left-1" style={SCREW} />
        <span aria-hidden className="absolute right-1 bottom-1" style={SCREW} />
        <span aria-hidden className="absolute top-1.5 left-2 text-[8px] font-black text-[#2a1a02]">
          SAFE
        </span>
        <span aria-hidden className="absolute top-1.5 right-2 text-[8px] font-black text-[#7f1d1d]">
          ARM
        </span>
        <span
          aria-hidden
          className="absolute top-1/2 left-1/2 size-[30px] -translate-x-1/2 -translate-y-1/2 rounded-full"
          style={{
            background: "radial-gradient(circle at 40% 35%, #e5e7eb, #6b7280 70%)",
            boxShadow: "0 0 0 3px #c48a1c",
          }}
        >
          <span
            className="absolute top-1/2 left-1/2 h-[18px] w-[6px] -translate-x-1/2 -translate-y-1/2 rounded-[2px] transition-transform duration-200"
            style={{
              background: "linear-gradient(90deg,#8a5a0c,#fff4c2,#c48a1c)",
              transform: `translate(-50%,-50%) rotate(${armed ? 45 : -45}deg)`,
            }}
          />
        </span>
      </button>
      <span id={`${id}-l`} className="text-[10px] font-bold tracking-wide uppercase">
        {label}
      </span>
      {reason.node}
    </span>
  );
}
