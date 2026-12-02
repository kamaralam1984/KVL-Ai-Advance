import { Badge } from "@/components/ui";
import type { Tag } from "@/lib/api/contracts";
import { cn } from "@/lib/utilities/cn";

import {
  ELIGIBILITY_LABEL,
  ELIGIBILITY_TONE,
  STATUS_LABEL,
  STATUS_TONE,
  TAG_CLASS,
} from "./labels";

export function StatusChip({ status }: { status: string }) {
  return <Badge tone={STATUS_TONE[status] ?? "neutral"}>{STATUS_LABEL[status] ?? status}</Badge>;
}

export function EligibilityChip({ value }: { value: keyof typeof ELIGIBILITY_LABEL }) {
  return <Badge tone={ELIGIBILITY_TONE[value] ?? "neutral"}>{ELIGIBILITY_LABEL[value]}</Badge>;
}

export function TagChip({ tag, className }: { tag: Tag; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex max-w-[10rem] items-center truncate rounded-full border px-2 py-0.5 text-[11px] font-medium",
        TAG_CLASS[tag.color_key] ?? TAG_CLASS.slate,
        className,
      )}
    >
      {tag.name}
    </span>
  );
}
