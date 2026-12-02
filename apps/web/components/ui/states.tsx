import { AlertTriangle, Inbox } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "@/lib/utilities/cn";

import { Button } from "./button";

export function EmptyState({
  title,
  description,
  icon,
  action,
  className,
  compact,
}: {
  title: string;
  description?: ReactNode;
  icon?: ReactNode;
  action?: ReactNode;
  className?: string;
  compact?: boolean;
}) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center text-center",
        compact ? "gap-1.5 px-4 py-6" : "gap-3 px-6 py-12",
        className,
      )}
    >
      <span
        aria-hidden="true"
        className="inline-flex size-10 items-center justify-center rounded-full border border-dashed border-panel-muted/40 text-panel-muted"
      >
        {icon ?? <Inbox size={18} />}
      </span>
      <p className="text-sm font-semibold text-panel-text">{title}</p>
      {description ? (
        <p className="max-w-sm text-[13px] leading-relaxed text-panel-muted">{description}</p>
      ) : null}
      {action}
    </div>
  );
}

export function ErrorState({
  title = "Something went wrong",
  description,
  requestId,
  onRetry,
  className,
}: {
  title?: string;
  description?: ReactNode;
  requestId?: string | null;
  onRetry?: () => void;
  className?: string;
}) {
  return (
    <div
      role="alert"
      className={cn("flex flex-col items-center gap-3 px-6 py-10 text-center", className)}
    >
      <span
        aria-hidden="true"
        className="inline-flex size-10 items-center justify-center rounded-full bg-danger/10 text-danger-ink"
      >
        <AlertTriangle size={18} />
      </span>
      <p className="text-sm font-semibold text-panel-text">{title}</p>
      {description ? <p className="max-w-sm text-[13px] text-panel-muted">{description}</p> : null}
      {requestId ? (
        <p className="font-mono text-xs text-panel-muted">
          Request ID: <span className="select-all">{requestId}</span>
        </p>
      ) : null}
      {onRetry ? (
        <Button variant="secondary" size="sm" onClick={onRetry}>
          Try again
        </Button>
      ) : null}
    </div>
  );
}
