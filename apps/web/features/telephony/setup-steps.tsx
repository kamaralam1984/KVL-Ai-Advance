import { CheckCircle2 } from "lucide-react";

import { cn } from "@/lib/utilities/cn";

/** The 7-step provider setup (Phase 6 spec §7). Steps 1–4 happen in the add wizard;
 *  5–7 (test, review capabilities, activate) on the provider page against real results. */
export const SETUP_STEPS = [
  "Provider",
  "Environment",
  "Credentials",
  "Save securely",
  "Connection test",
  "Capabilities",
  "Activate",
] as const;

export function SetupSteps({ current, label }: { current: number; label?: string }) {
  return (
    <ol
      aria-label={label ?? "Provider setup steps"}
      className="flex flex-wrap gap-x-4 gap-y-2 text-[13px]"
    >
      {SETUP_STEPS.map((name, i) => {
        const done = i < current;
        const active = i === current;
        return (
          <li
            key={name}
            aria-current={active ? "step" : undefined}
            className={cn("flex items-center gap-1.5", active ? "font-medium" : "text-panel-muted")}
          >
            <span
              aria-hidden="true"
              className={cn(
                "inline-flex size-6 items-center justify-center rounded-full border text-xs font-semibold",
                done && "border-success bg-success/15 text-success-ink",
                active && "border-primary bg-primary text-white",
                !done && !active && "border-panel-border text-panel-muted",
              )}
            >
              {done ? <CheckCircle2 size={14} /> : i + 1}
            </span>
            {name}
            <span className="sr-only">{done ? " (done)" : active ? " (current)" : ""}</span>
          </li>
        );
      })}
    </ol>
  );
}
