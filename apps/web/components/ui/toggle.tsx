"use client";

import { useId } from "react";

import { GOLD_BRUSHED } from "@/components/device/metal";
import { cn } from "@/lib/utilities/cn";

const GOLD_EDGE = "#c48a1c";

import { useDisabledReason } from "./disabled-reason";

export interface ToggleProps {
  label: string;
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
  disabled?: boolean;
  disabledReason?: string;
  tone?: "panel" | "shell";
  /** Keep the label for assistive tech only (e.g. inside a labelled table column). */
  hideLabel?: boolean;
}

/** Accessible switch (role="switch"); Space/Enter toggle via native button semantics. */
export function Toggle({
  label,
  checked,
  onCheckedChange,
  disabled,
  disabledReason,
  hideLabel,
  tone = "panel",
}: ToggleProps) {
  const id = useId();
  const isDisabled = Boolean(disabled || disabledReason);
  const reason = useDisabledReason(disabledReason);
  return (
    <div className="inline-flex items-center gap-2.5">
      {/* Machine-panel slide switch: dark steel slot, engraved ON/OFF, polished-gold
          slider with a sheen; an LED glows green when ON. */}
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={checked}
        disabled={isDisabled}
        title={disabledReason}
        aria-describedby={reason.describedBy}
        onClick={() => onCheckedChange(!checked)}
        className={cn(
          "relative inline-flex h-6 w-[52px] shrink-0 items-center rounded-[6px] p-[2px]",
          "outline-none focus-visible:ring-2 focus-visible:ring-[#f3c64d] focus-visible:ring-offset-2",
          "disabled:cursor-not-allowed disabled:opacity-50",
        )}
        style={{
          background: "linear-gradient(180deg, #0b0d11, #23262e)",
          boxShadow: `inset 0 2px 4px rgba(0,0,0,.7), 0 0 0 1px ${GOLD_EDGE}${checked ? ", 0 0 8px rgba(61,220,151,.55)" : ""}`,
        }}
      >
        <span
          aria-hidden="true"
          className="pointer-events-none absolute inset-y-0 flex w-1/2 items-center justify-center text-[8px] font-black tracking-wider"
          style={{
            left: checked ? 2 : "auto",
            right: checked ? "auto" : 2,
            color: checked ? "#3ddc97" : "#9aa1b2",
          }}
        >
          {checked ? "ON" : "OFF"}
        </span>
        <span
          aria-hidden="true"
          className="kvl-gold-sheen relative inline-block h-5 w-[24px] rounded-[4px] transition-transform duration-[var(--duration-base)] ease-[var(--ease-standard)]"
          style={{
            transform: checked ? "translateX(24px)" : "translateX(0)",
            background: GOLD_BRUSHED,
            boxShadow:
              "inset 0 1px 0 rgba(255,255,255,.7), inset 0 -1px 2px rgba(0,0,0,.35), 0 1px 3px rgba(0,0,0,.6)",
          }}
        >
          <span className="absolute inset-y-[4px] left-1/2 w-[2px] -translate-x-[3px] rounded bg-[rgba(42,26,2,.45)]" />
          <span className="absolute inset-y-[4px] left-1/2 w-[2px] translate-x-[1px] rounded bg-[rgba(42,26,2,.45)]" />
        </span>
      </button>
      <label
        htmlFor={id}
        className={cn(
          "text-sm",
          tone === "panel" ? "text-panel-text" : "text-shell-text",
          hideLabel && "sr-only",
        )}
      >
        {label}
      </label>
      {reason.node}
    </div>
  );
}
