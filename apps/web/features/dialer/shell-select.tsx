"use client";

import { useId } from "react";

import { cn } from "@/lib/utilities/cn";

/** Native select styled for the dark dialer device (the design-system Select is for
 * light panels). Always labelled; disabled options keep their reason in the label. */
export function ShellSelect({
  label,
  value,
  onChange,
  options,
  hint,
  disabled,
  className,
}: {
  label: string;
  value?: string;
  onChange: (value: string) => void;
  options: ReadonlyArray<{ value: string; label: string; disabled?: boolean }>;
  hint?: string | null;
  disabled?: boolean;
  className?: string;
}) {
  const id = useId();
  return (
    <div className={cn("flex min-w-0 flex-col gap-1", className)}>
      <label
        htmlFor={id}
        className="text-[11px] font-semibold tracking-wide text-shell-muted uppercase"
      >
        {label}
      </label>
      <select
        id={id}
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
        aria-describedby={hint ? `${id}-hint` : undefined}
        className="h-9 w-full min-w-0 rounded-[var(--radius-sm)] border border-shell-border bg-shell-elevated px-2.5 pr-8 text-sm text-shell-text focus-visible:border-secondary disabled:cursor-not-allowed disabled:opacity-60"
      >
        {options.map((o) => (
          <option key={o.value} value={o.value} disabled={o.disabled}>
            {o.label}
          </option>
        ))}
      </select>
      {hint ? (
        <p id={`${id}-hint`} className="text-[11px] text-shell-muted">
          {hint}
        </p>
      ) : null}
    </div>
  );
}
