import { cn } from "@/lib/utilities/cn";

export type StatusState = "online" | "degraded" | "offline" | "idle" | "checking" | "planned";

const meta: Record<StatusState, { color: string; label: string }> = {
  online: { color: "bg-success", label: "Online" },
  degraded: { color: "bg-warning", label: "Degraded" },
  offline: { color: "bg-danger", label: "Offline" },
  idle: { color: "bg-idle", label: "Idle" },
  checking: { color: "bg-info", label: "Checking" },
  planned: { color: "bg-transparent border border-dashed border-idle", label: "Not installed" },
};

export interface StatusIndicatorProps {
  state: StatusState;
  /** Visible text. Defaults to the state's name — status is never colour-only. */
  label?: string;
  hideLabel?: boolean;
  /**
   * Pulse only when the underlying state is genuinely active (e.g. a live health
   * check succeeded). Never pass `true` for placeholder or demo state.
   */
  pulse?: boolean;
  className?: string;
  labelClassName?: string;
}

/** Hardware-style status LED with an always-present text label. */
export function StatusIndicator({
  state,
  label,
  hideLabel,
  pulse,
  className,
  labelClassName,
}: StatusIndicatorProps) {
  const m = meta[state];
  const text = label ?? m.label;
  return (
    <span className={cn("inline-flex items-center gap-2", className)} data-state={state}>
      <span
        aria-hidden="true"
        data-testid="status-led"
        className={cn(
          "relative inline-block size-2 shrink-0 rounded-full",
          m.color,
          state !== "planned" && state !== "idle" && "shadow-[0_0_0_3px_rgb(255_255_255/0.04)]",
          pulse && "motion-safe:animate-led-pulse",
        )}
      />
      <span className={cn(hideLabel && "sr-only", labelClassName)}>{text}</span>
    </span>
  );
}
