import { cn } from "@/lib/utilities/cn";

/** Loading placeholder. Use only while data is actually loading. */
export function Skeleton({
  className,
  tone = "panel",
}: {
  className?: string;
  tone?: "panel" | "shell";
}) {
  return (
    <span
      aria-hidden="true"
      data-testid="skeleton"
      className={cn(
        "block animate-pulse rounded-[var(--radius-sm)]",
        tone === "panel" ? "bg-panel-border/70" : "bg-shell-elevated",
        className,
      )}
    />
  );
}
