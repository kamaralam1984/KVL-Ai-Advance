import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from "react";

import { cn } from "@/lib/utilities/cn";

import { useDisabledReason } from "./disabled-reason";
import { Spinner } from "./spinner";

type Variant = "primary" | "secondary" | "ghost" | "danger" | "success";
type Size = "sm" | "md" | "lg";
type Tone = "panel" | "shell";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: Size;
  /** Which surface the button sits on; adjusts neutral variants for contrast. */
  tone?: Tone;
  loading?: boolean;
  leadingIcon?: ReactNode;
  /**
   * Why the action is unavailable. When set the button is disabled, and the reason is
   * exposed as its accessible description and tooltip — no silent dead buttons.
   */
  disabledReason?: string;
}

const base =
  "inline-flex items-center justify-center gap-2 font-medium rounded-[var(--radius-sm)] select-none " +
  "transition-colors duration-[var(--duration-fast)] ease-[var(--ease-standard)] " +
  "disabled:cursor-not-allowed disabled:opacity-55 whitespace-nowrap";

const sizes: Record<Size, string> = {
  sm: "h-8 px-3 text-[13px]",
  md: "h-9 px-4 text-sm",
  lg: "h-11 px-5 text-[15px]",
};

const variants: Record<Tone, Record<Variant, string>> = {
  panel: {
    primary: "bg-primary text-white hover:enabled:bg-primary-hover",
    secondary:
      "bg-panel-surface text-panel-text border border-panel-border hover:enabled:bg-panel-sunken",
    ghost: "text-panel-text hover:enabled:bg-panel-sunken",
    danger: "bg-danger-ink text-white hover:enabled:brightness-90",
    success: "bg-success-ink text-white hover:enabled:brightness-110",
  },
  shell: {
    primary: "bg-primary text-white hover:enabled:bg-primary-hover",
    secondary:
      "bg-shell-elevated text-shell-text border border-shell-border hover:enabled:border-shell-muted/50",
    ghost: "text-shell-text hover:enabled:bg-shell-elevated",
    danger: "bg-danger-ink text-white hover:enabled:brightness-90",
    success: "bg-success-ink text-white hover:enabled:brightness-110",
  },
};

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  {
    variant = "primary",
    size = "md",
    tone = "panel",
    loading = false,
    leadingIcon,
    disabledReason,
    disabled,
    className,
    children,
    type = "button",
    title,
    "aria-describedby": ariaDescribedBy,
    ...rest
  },
  ref,
) {
  const isDisabled = Boolean(disabled || disabledReason || loading);
  const reason = useDisabledReason(disabledReason, ariaDescribedBy);
  return (
    <>
      <button
        ref={ref}
        type={type}
        disabled={isDisabled}
        aria-busy={loading || undefined}
        title={disabledReason ?? title}
        aria-describedby={reason.describedBy}
        className={cn(base, sizes[size], variants[tone][variant], className)}
        {...rest}
      >
        {loading ? <Spinner size="sm" label="Working" /> : leadingIcon}
        {children}
      </button>
      {reason.node}
    </>
  );
});
