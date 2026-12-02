import { Badge } from "@/components/ui";

import {
  CALL_STATUS_LABEL,
  CALL_STATUS_TONE,
  PROVIDER_STATUS_LABEL,
  PROVIDER_STATUS_TONE,
} from "./labels";

export function CallStatusChip({ status }: { status: string }) {
  return (
    <Badge tone={CALL_STATUS_TONE[status] ?? "neutral"}>
      {CALL_STATUS_LABEL[status] ?? status}
    </Badge>
  );
}

export function ProviderStatusChip({ status, enabled }: { status: string; enabled: boolean }) {
  const label = PROVIDER_STATUS_LABEL[status] ?? status;
  return (
    <span className="inline-flex items-center gap-1.5">
      <Badge tone={PROVIDER_STATUS_TONE[status] ?? "neutral"}>{label}</Badge>
      {enabled ? <Badge tone="success">Active</Badge> : null}
    </span>
  );
}
