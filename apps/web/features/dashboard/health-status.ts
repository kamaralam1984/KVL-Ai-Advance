import type { StatusState } from "@/components/ui";
import type { HealthStatus } from "@/lib/api/contracts";

export const HEALTH_LED: Record<HealthStatus, StatusState> = {
  operational: "online",
  degraded: "degraded",
  offline: "offline",
  unknown: "idle",
  not_configured: "planned",
};

export const HEALTH_LABEL: Record<HealthStatus, string> = {
  operational: "Operational",
  degraded: "Degraded",
  offline: "Offline",
  unknown: "Not verified",
  not_configured: "Not configured",
};

export const HEALTH_TEXT: Record<HealthStatus, string> = {
  operational: "text-success-ink",
  degraded: "text-warning-ink",
  offline: "text-danger-ink",
  unknown: "text-panel-muted",
  not_configured: "text-panel-muted",
};
