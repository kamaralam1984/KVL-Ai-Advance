"use client";

import type { CSSProperties, ReactNode } from "react";

/**
 * Hardware-style "device" skin. It is always dark, like studio gear, in both themes.
 * Colours are local custom properties so knobs, meters and readouts share one palette.
 */
const SKIN: CSSProperties & Record<`--${string}`, string> = {
  "--dev-bg": "#15171c",
  "--dev-face": "#1c1f26",
  "--dev-well": "#0e1014",
  "--dev-border": "#2b2f39",
  "--dev-text": "#e8eaf0",
  "--dev-muted": "#9aa1b2", // ≥ 4.5:1 on --dev-face
  "--dev-readout": "#9ecbff",
  "--dev-accent": "#7c8cff",
  "--dev-glow": "rgba(124,140,255,.55)",
  "--dev-track": "#323744",
  "--dev-tick": "#4a5060",
  // Knobs: polished gold (metal caps, gold value arc).
  "--dev-gold": "#f3c64d",
  "--dev-gold-glow": "rgba(255,206,84,.6)",
  "--dev-gold-hi": "#fff4c2",
  "--dev-gold-mid": "#e2ac2f",
  "--dev-gold-lo": "#8a5a0c",
  "--dev-gold-deep": "#5c3a05",
  "--dev-pointer": "#2a1a02",
  "--dev-ok": "#3ddc97",
  "--dev-warn": "#ffc857",
  "--dev-bad": "#ff6b6b",
};

export function Device({
  title,
  subtitle,
  status,
  children,
  className = "",
}: {
  title: string;
  subtitle?: string;
  /** Right side of the header, e.g. a live/idle lamp. */
  status?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section
      aria-label={title}
      style={SKIN}
      className={`rounded-[14px] border border-[var(--dev-border)] bg-[var(--dev-bg)] p-1.5 text-[var(--dev-text)] shadow-[0_10px_30px_rgba(0,0,0,.35)] ${className}`}
    >
      <div className="rounded-[10px] bg-[var(--dev-face)] bg-[linear-gradient(180deg,rgba(255,255,255,.035),transparent_40%)] p-4">
        <header className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-extrabold tracking-[0.22em] uppercase">{title}</h3>
            {subtitle ? <p className="text-[11px] text-[var(--dev-muted)]">{subtitle}</p> : null}
          </div>
          {status}
        </header>
        {children}
      </div>
    </section>
  );
}

/** A slim device strip (no header) for embedding one meter or readout in a page. */
export function DeviceStrip({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <div
      style={SKIN}
      className={`rounded-[10px] border border-[var(--dev-border)] bg-[var(--dev-face)] p-2.5 text-[var(--dev-text)] ${className}`}
    >
      {children}
    </div>
  );
}

/** Recessed display area (screens, scopes, meters). */
export function DeviceWell({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={`rounded-[8px] border border-black/40 bg-[var(--dev-well)] shadow-[inset_0_2px_8px_rgba(0,0,0,.6)] ${className}`}
    >
      {children}
    </div>
  );
}

/** Status lamp. `on` must reflect a real state (e.g. the mic stream is live). */
export function Lamp({
  on,
  label,
  tone = "ok",
}: {
  on: boolean;
  label: string;
  tone?: "ok" | "warn" | "bad";
}) {
  const color = `var(--dev-${tone})`;
  return (
    <span className="inline-flex items-center gap-1.5 text-[10px] font-semibold tracking-[0.16em] uppercase">
      <span
        aria-hidden="true"
        className="h-2 w-2 rounded-full"
        style={{
          background: on ? color : "var(--dev-track)",
          boxShadow: on ? `0 0 6px ${color}` : "none",
        }}
      />
      <span className={on ? "text-[var(--dev-text)]" : "text-[var(--dev-muted)]"}>{label}</span>
    </span>
  );
}

/**
 * Segmented LED meter. `level` is 0..1 (already scaled by the caller from a real
 * measurement); `null` means "no signal source" and renders unlit.
 */
export function LedMeter({
  label,
  level,
  segments = 20,
  valueText,
}: {
  label: string;
  level: number | null;
  segments?: number;
  valueText?: string;
}) {
  const lit = level === null ? 0 : Math.round(Math.min(1, Math.max(0, level)) * segments);
  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-baseline justify-between text-[10px] font-semibold tracking-[0.16em] uppercase">
        <span>{label}</span>
        <span className="font-mono tracking-normal text-[var(--dev-readout)] normal-case">
          {valueText ?? (level === null ? "—" : "")}
        </span>
      </div>
      <div
        role="meter"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        // role=meter requires a value: 0 with "No signal" when there is no source.
        aria-valuenow={level === null ? 0 : Math.round(level * 100)}
        aria-valuetext={valueText ?? (level === null ? "No signal" : `${Math.round(level * 100)}%`)}
        className="flex h-3 gap-[2px]"
      >
        {Array.from({ length: segments }, (_, i) => {
          const f = i / segments;
          const tone = f >= 0.85 ? "bad" : f >= 0.65 ? "warn" : "ok";
          const on = i < lit;
          return (
            <span
              key={i}
              aria-hidden="true"
              className="flex-1 rounded-[1px]"
              style={{
                background: on ? `var(--dev-${tone})` : "var(--dev-track)",
                opacity: on ? 1 : 0.55,
                boxShadow: on ? `0 0 4px var(--dev-${tone})` : "none",
              }}
            />
          );
        })}
      </div>
    </div>
  );
}

/** Numeric readout tile (e.g. RTT 84 ms). Shows "—" when the value is unknown. */
export function Readout({
  label,
  value,
  unit,
  tone,
}: {
  label: string;
  value: string | null;
  unit?: string;
  tone?: "ok" | "warn" | "bad";
}) {
  return (
    <div className="flex flex-col items-center rounded-[8px] border border-black/40 bg-[var(--dev-well)] px-3 py-2 shadow-[inset_0_2px_6px_rgba(0,0,0,.5)]">
      <span className="text-[9px] font-semibold tracking-[0.18em] text-[var(--dev-muted)] uppercase">
        {label}
      </span>
      <span
        className="font-mono text-lg tabular-nums"
        style={{ color: tone ? `var(--dev-${tone})` : "var(--dev-readout)" }}
      >
        {value ?? "—"}
        {value !== null && unit ? (
          <span className="ml-0.5 text-[10px] text-[var(--dev-muted)]">{unit}</span>
        ) : null}
      </span>
    </div>
  );
}
