"use client";

import { cn } from "@/lib/utilities/cn";

import { KEYPAD } from "./labels";

/**
 * 12-key phone keypad. Buttons are real <button>s (mouse, touch, keyboard, screen
 * readers); "0" long-press is not used — "+" has its own accessible label on the key.
 */
export function Keypad({
  onPress,
  disabled,
  label = "Dial pad",
  compact,
  allowPlus = true,
}: {
  onPress: (symbol: string) => void;
  disabled?: boolean;
  label?: string;
  compact?: boolean;
  /** Show a separate "+" action on the 0 key (number entry, not in-call tones). */
  allowPlus?: boolean;
}) {
  return (
    <div role="group" aria-label={label} className="grid grid-cols-3 gap-2 sm:gap-2.5">
      {KEYPAD.map(({ key, letters }) => (
        <div key={key} className="relative">
          <button
            type="button"
            disabled={disabled}
            onClick={() => onPress(key)}
            aria-label={key === "*" ? "Star" : key === "#" ? "Pound" : key}
            className={cn(
              "flex w-full flex-col items-center justify-center rounded-[var(--radius-md)] border border-shell-border",
              "bg-shell-elevated text-shell-text transition-[background-color,transform] duration-[var(--duration-fast)]",
              "hover:enabled:bg-[#1a2a45] active:enabled:scale-[0.96] motion-reduce:active:enabled:scale-100",
              "disabled:cursor-not-allowed disabled:opacity-50",
              compact ? "h-12" : "h-14 sm:h-[3.75rem]",
            )}
          >
            <span className="text-xl font-medium leading-none tabular-nums">{key}</span>
            <span
              aria-hidden="true"
              className="mt-1 h-3 text-[10px] font-semibold tracking-[0.18em] text-shell-muted"
            >
              {key === "0" ? "" : letters}
            </span>
          </button>
          {key === "0" && allowPlus ? (
            <button
              type="button"
              disabled={disabled}
              onClick={() => onPress("+")}
              aria-label="Plus (international prefix)"
              className="absolute right-1 bottom-1 flex size-7 items-center justify-center rounded-full text-[13px] font-semibold text-secondary hover:enabled:bg-shell-bg disabled:opacity-50"
            >
              +
            </button>
          ) : null}
        </div>
      ))}
    </div>
  );
}
