import type { HTMLAttributes, ReactNode } from "react";

import { cn } from "@/lib/utilities/cn";

export interface PanelProps extends Omit<HTMLAttributes<HTMLElement>, "title"> {
  title?: ReactNode;
  icon?: ReactNode;
  /** Right side of the header: badges, filters, actions. */
  actions?: ReactNode;
  surface?: "panel" | "shell";
  bodyClassName?: string;
  headingLevel?: "h2" | "h3";
  /** Polished metal plate finish (owner reference panels). */
  finish?: "gold" | "chrome" | "blue" | "maroon" | "silver";
}

/** Primary content container. Light ("panel") or dark ("shell") surface. */
export function Panel({
  title,
  icon,
  actions,
  surface = "panel",
  className,
  bodyClassName,
  headingLevel: H = "h2",
  finish = surface === "panel" ? "gold" : undefined,
  children,
  ...rest
}: PanelProps) {
  const isPanel = surface === "panel";
  if (finish) {
    return (
      <section
        className={cn(
          "kvl-metal flex min-w-0 flex-col",
          finish !== "gold" && `kvl-metal-${finish}`,
          className,
        )}
        data-finish={finish}
        {...rest}
      >
        {title ? (
          <header className="kvl-metal-head flex items-center justify-between gap-3">
            <H className="kvl-metal-tab flex min-w-0 items-center gap-2">
              {icon ? <span aria-hidden="true">{icon}</span> : null}
              <span className="truncate">{title}</span>
            </H>
            {actions ? (
              <div className="kvl-metal-actions flex shrink-0 items-center gap-2 text-panel-text">
                {actions}
              </div>
            ) : null}
          </header>
        ) : null}
        <div className={cn("kvl-metal-screen flex-1 p-4 text-panel-text", bodyClassName)}>
          {children}
        </div>
      </section>
    );
  }
  return (
    <section
      className={cn(
        "flex min-w-0 flex-col rounded-[var(--radius-lg)] border",
        isPanel
          ? "kvl-plate border-panel-border bg-panel-surface text-panel-text shadow-[var(--shadow-panel)]"
          : "kvl-casing border-shell-border bg-shell-surface text-shell-text shadow-[var(--shadow-shell)]",
        className,
      )}
      {...rest}
    >
      {title ? (
        <header
          className={cn(
            "flex min-h-12 items-center justify-between gap-3 border-b px-4 py-2.5",
            isPanel ? "kvl-plate-head border-panel-border" : "border-shell-border",
          )}
        >
          <H className="flex min-w-0 items-center gap-2 text-[15px] font-semibold tracking-[-0.01em]">
            {icon ? (
              <span aria-hidden="true" className={isPanel ? "text-primary-ink" : "text-secondary"}>
                {icon}
              </span>
            ) : null}
            <span className="truncate">{title}</span>
          </H>
          {actions ? <div className="flex shrink-0 items-center gap-2">{actions}</div> : null}
        </header>
      ) : null}
      <div className={cn("flex-1 p-4", bodyClassName)}>{children}</div>
    </section>
  );
}

/** Lightweight bordered box for nested groupings. */
export function Card({ className, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        "rounded-[var(--radius-md)] border border-panel-border bg-panel-surface p-4 shadow-[inset_0_1px_0_rgba(255,255,255,.07),0_1px_3px_rgba(0,0,0,.5)]",
        className,
      )}
      {...rest}
    />
  );
}
