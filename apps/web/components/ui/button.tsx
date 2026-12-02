import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from "react";

import { cn } from "@/lib/utilities/cn";

import { useDisabledReason } from "./disabled-reason";
import { Spinner } from "./spinner";

type Variant = "primary" | "secondary" | "ghost" | "danger" | "success" | "bronze";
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
  // Machine keys (styles/machine.css): polished gold, steel/gunmetal and enamel.
  panel: {
    primary: "kvl-key kvl-key-gold",
    secondary: "kvl-key kvl-key-steel",
    ghost: "text-panel-text hover:enabled:bg-panel-sunken",
    danger: "kvl-key kvl-key-red",
    success: "kvl-key kvl-key-green",
    bronze: "kvl-bronze-key font-semibold",
  },
  shell: {
    primary: "kvl-key kvl-key-gold",
    secondary: "kvl-key kvl-key-gunmetal",
    ghost: "text-shell-text hover:enabled:bg-shell-elevated",
    danger: "kvl-key kvl-key-red",
    success: "kvl-key kvl-key-green",
    bronze: "kvl-bronze-key font-semibold",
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
