"use client";

import { type KeyboardEvent, type PointerEvent, type WheelEvent, useId, useRef } from "react";

/**
 * Rotary knob (hardware-style), an accessible `role="slider"`.
 *
 * Drag up/right to increase, down/left to decrease (hold Shift for fine control).
 * Mouse wheel, arrow keys, PageUp/PageDown and Home/End also work. Double-click resets.
 * The knob only reports values: whatever it controls must apply them for real.
 */
export interface KnobProps {
  label: string;
  value: number;
  min: number;
  max: number;
  step?: number;
  defaultValue?: number;
  onChange: (value: number) => void;
  /** Formats the readout and the screen-reader value, e.g. `(v) => `${v} dB``. */
  format?: (value: number) => string;
  /** Labels under the knob's start and end, like "SLOW" / "FAST". */
  minLabel?: string;
  maxLabel?: string;
  size?: number;
  disabled?: boolean;
  /** Draw the value arc from the centre (for bipolar controls such as pitch or gain). */
  bipolar?: boolean;
  hint?: string;
}

const SWEEP = 270; // degrees from min to max
const START = -135;

export function Knob({
  label,
  value,
  min,
  max,
  step = 1,
  defaultValue,
  onChange,
  format = (v) => String(v),
  minLabel,
  maxLabel,
  size = 88,
  disabled,
  bipolar,
  hint,
}: KnobProps) {
  const id = useId();
  const drag = useRef<{ y: number; x: number; v: number } | null>(null);
  const decimals = (String(step).split(".")[1] ?? "").length;
  const clamp = (v: number) => {
    const snapped = Math.round((v - min) / step) * step + min;
    return Number(Math.min(max, Math.max(min, snapped)).toFixed(decimals));
  };
  const set = (v: number) => {
    const next = clamp(v);
    if (!disabled && next !== value) onChange(next);
  };
  const range = max - min;
  const frac = range > 0 ? (value - min) / range : 0;
  const angle = START + frac * SWEEP;

  function onPointerDown(e: PointerEvent<HTMLDivElement>) {
    if (disabled) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    e.currentTarget.focus();
    drag.current = { y: e.clientY, x: e.clientX, v: value };
  }
  function onPointerMove(e: PointerEvent<HTMLDivElement>) {
    const d = drag.current;
    if (!d) return;
    const px = d.y - e.clientY + (e.clientX - d.x); // up or right = more
    const perPx = range / (e.shiftKey ? 800 : 200);
    set(d.v + px * perPx);
  }
  function onPointerUp() {
    drag.current = null;
  }
  function onWheel(e: WheelEvent<HTMLDivElement>) {
    if (disabled || document.activeElement !== e.currentTarget) return;
    set(value + (e.deltaY < 0 ? step : -step));
  }
  function onKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    const big = Math.max(step, range / 10);
    const map: Record<string, number> = {
      ArrowUp: value + step,
      ArrowRight: value + step,
      ArrowDown: value - step,
      ArrowLeft: value - step,
      PageUp: value + big,
      PageDown: value - big,
      Home: min,
      End: max,
    };
    if (e.key in map) {
      e.preventDefault();
      set(map[e.key]!);
    }
  }

  // Value arc (SVG). Coordinates in a 100×100 box, rounded so the server (Node) and the
  // browser render identical strings — their Math.sin/cos can differ in the last digits,
  // which caused a hydration mismatch.
  const r = 44;
  const polar = (deg: number) => {
    const rad = ((deg - 90) * Math.PI) / 180;
    return [svgNum(50 + r * Math.cos(rad)), svgNum(50 + r * Math.sin(rad))] as const;
  };
  const arc = (from: number, to: number) => {
    if (Math.abs(to - from) < 0.01) return "";
    const [x1, y1] = polar(Math.min(from, to));
    const [x2, y2] = polar(Math.max(from, to));
    const large = Math.abs(to - from) > 180 ? 1 : 0;
    return `M ${x1} ${y1} A ${r} ${r} 0 ${large} 1 ${x2} ${y2}`;
  };
  const zeroAngle = bipolar ? START + ((0 - min) / range) * SWEEP : START;
  const ticks = Array.from({ length: 11 }, (_, i) => START + (i * SWEEP) / 10);

  return (
    <div
      className="flex flex-col items-center gap-1.5 select-none"
      data-disabled={disabled || undefined}
    >
      <div
        role="slider"
        tabIndex={disabled ? -1 : 0}
        aria-label={label}
        aria-valuemin={min}
        aria-valuemax={max}
        aria-valuenow={value}
        aria-valuetext={format(value)}
        aria-disabled={disabled || undefined}
        aria-describedby={hint ? `${id}-hint` : undefined}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
        onWheel={onWheel}
        onKeyDown={onKeyDown}
        onDoubleClick={() => defaultValue !== undefined && set(defaultValue)}
        className="relative cursor-ns-resize touch-none rounded-full outline-none focus-visible:ring-2 focus-visible:ring-[var(--dev-gold)] focus-visible:ring-offset-2 focus-visible:ring-offset-[var(--dev-bg)] aria-disabled:cursor-not-allowed aria-disabled:opacity-50"
        style={{ width: size, height: size }}
      >
        <svg viewBox="0 0 100 100" className="absolute inset-0 h-full w-full" aria-hidden="true">
          {ticks.map((t) => {
            const rad = ((t - 90) * Math.PI) / 180;
            return (
              <line
                key={t}
                x1={svgNum(50 + 49 * Math.cos(rad))}
                y1={svgNum(50 + 49 * Math.sin(rad))}
                x2={svgNum(50 + 46.5 * Math.cos(rad))}
                y2={svgNum(50 + 46.5 * Math.sin(rad))}
                stroke="var(--dev-tick)"
                strokeWidth="1"
              />
            );
          })}
          <path
            d={arc(START, START + SWEEP)}
            stroke="var(--dev-track)"
            strokeWidth="3.5"
            fill="none"
            strokeLinecap="round"
          />
          <path
            d={arc(zeroAngle, angle)}
            stroke="var(--dev-gold)"
            strokeWidth="3.5"
            fill="none"
            strokeLinecap="round"
            style={{ filter: "drop-shadow(0 0 4px var(--dev-gold-glow))" }}
          />
        </svg>
        {/* Gold knob: a dark bezel, a brushed-gold cap that turns with the value, and a
            specular highlight that stays fixed (like light on real polished metal). */}
        <div
          className="absolute rounded-full"
          style={{
            inset: size * 0.13,
            background: "radial-gradient(circle at 50% 40%, #3b2a0a, #120c02 75%)",
            boxShadow: "0 5px 12px rgba(0,0,0,.6), inset 0 0 0 1px rgba(255,214,110,.25)",
          }}
        />
        <div
          className="absolute overflow-hidden rounded-full"
          style={{
            inset: size * 0.17,
            transform: `rotate(${angle}deg)`,
            background: [
              // fine concentric "machined" rings
              "repeating-radial-gradient(circle at 50% 50%, rgba(255,255,255,.07) 0 1px, rgba(0,0,0,.05) 1px 2px)",
              // brushed sheen that rotates with the cap
              "conic-gradient(from 0deg, var(--dev-gold-mid), var(--dev-gold-hi) 12%, var(--dev-gold) 22%, var(--dev-gold-lo) 38%, var(--dev-gold-mid) 50%, var(--dev-gold-hi) 62%, var(--dev-gold) 72%, var(--dev-gold-lo) 88%, var(--dev-gold-mid))",
            ].join(", "),
            boxShadow: "inset 0 2px 2px rgba(255,248,214,.55), inset 0 -3px 5px rgba(60,35,0,.65)",
          }}
        >
          <span
            className="absolute left-1/2 top-[7%] h-[26%] w-[3px] -translate-x-1/2 rounded-full"
            style={{
              background: "var(--dev-pointer)",
              boxShadow: "0 1px 0 rgba(255,240,190,.6)",
            }}
          />
        </div>
        <div
          aria-hidden="true"
          className="pointer-events-none absolute rounded-full"
          style={{
            inset: size * 0.17,
            background:
              "radial-gradient(ellipse 60% 40% at 38% 26%, rgba(255,255,255,.75), rgba(255,255,255,0) 70%), radial-gradient(circle at 70% 85%, rgba(255,220,130,.25), transparent 45%)",
            mixBlendMode: "screen",
          }}
        />
      </div>
      <div
        className="flex w-full items-center justify-between gap-2 px-1 text-[9px] font-medium tracking-wider text-[var(--dev-muted)] uppercase"
        aria-hidden="true"
      >
        <span>{minLabel}</span>
        <span>{maxLabel}</span>
      </div>
      <p className="text-[11px] font-bold tracking-[0.18em] text-[var(--dev-text)] uppercase">
        {label}
      </p>
      <p className="font-mono text-xs tabular-nums text-[var(--dev-readout)]" aria-hidden="true">
        {format(value)}
      </p>
      {hint ? (
        <p
          id={`${id}-hint`}
          className="max-w-[12rem] text-center text-[10px] text-[var(--dev-muted)]"
        >
          {hint}
        </p>
      ) : null}
    </div>
  );
}

/** SVG coordinate rounded to 3 decimals (sub-pixel at any knob size). */
function svgNum(n: number): number {
  return Math.round(n * 1000) / 1000;
}
