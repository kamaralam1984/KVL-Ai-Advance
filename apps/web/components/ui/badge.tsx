import type { ReactNode } from "react";

import { cn } from "@/lib/utilities/cn";

export type BadgeTone = "neutral" | "info" | "success" | "warning" | "danger" | "planned" | "demo";

const panelTones: Record<BadgeTone, string> = {
  neutral: "bg-panel-sunken text-panel-muted border-panel-border",
  info: "bg-info/10 text-info-ink border-info/30",
  success: "bg-success/12 text-success-ink border-success/35",
  warning: "bg-warning/15 text-warning-ink border-warning/40",
  danger: "bg-danger/10 text-danger-ink border-danger/30",
  planned: "bg-panel-sunken text-panel-muted border-dashed border-panel-muted/40",
  demo: "bg-warning/15 text-warning-ink border-warning/40",
};
const shellTones: Record<BadgeTone, string> = {
  neutral: "bg-shell-elevated text-shell-muted border-shell-border",
  info: "bg-info/12 text-info border-info/30",
  success: "bg-success/12 text-success border-success/30",
  warning: "bg-warning/12 text-warning border-warning/35",
  danger: "bg-danger/12 text-danger border-danger/35",
  planned: "bg-transparent text-shell-muted border-dashed border-shell-muted/40",
  demo: "bg-warning/12 text-warning border-warning/35",
};

export function Badge({
  tone = "neutral",
  surface = "panel",
  children,
  className,
}: {
  tone?: BadgeTone;
  surface?: "panel" | "shell";
  children: ReactNode;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "kvl-tag inline-flex items-center gap-1 whitespace-nowrap rounded-full border px-2 py-0.5 text-[11px] font-semibold uppercase tracking-[0.04em]",
        (surface === "panel" ? panelTones : shellTones)[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}
