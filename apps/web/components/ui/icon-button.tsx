import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from "react";

import { cn } from "@/lib/utilities/cn";

import { useDisabledReason } from "./disabled-reason";

export interface IconButtonProps extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, "children"> {
  /** Required accessible name — icon-only controls must be labelled. */
  label: string;
  icon: ReactNode;
  tone?: "panel" | "shell";
  disabledReason?: string;
}

export const IconButton = forwardRef<HTMLButtonElement, IconButtonProps>(function IconButton(
  {
    label,
    icon,
    tone = "shell",
    disabledReason,
    disabled,
    className,
    type = "button",
    "aria-describedby": ariaDescribedBy,
    ...rest
  },
  ref,
) {
  const reason = useDisabledReason(disabledReason, ariaDescribedBy);
  return (
    <>
      <button
        ref={ref}
        type={type}
        aria-label={label}
        title={disabledReason ?? label}
        aria-describedby={reason.describedBy}
        disabled={Boolean(disabled || disabledReason)}
        className={cn(
          "inline-flex size-9 items-center justify-center rounded-[var(--radius-sm)] transition-colors",
          "duration-[var(--duration-fast)] disabled:cursor-not-allowed disabled:opacity-50",
          tone === "shell"
            ? "text-shell-muted hover:enabled:bg-shell-elevated hover:enabled:text-shell-text"
            : "text-panel-muted hover:enabled:bg-panel-sunken hover:enabled:text-panel-text",
          className,
        )}
        {...rest}
      >
        <span aria-hidden="true" className="inline-flex">
          {icon}
        </span>
      </button>
      {reason.node}
    </>
  );
});
