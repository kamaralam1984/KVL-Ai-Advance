import type { Metadata } from "next";
import Link from "next/link";

import { PageHeader } from "@/components/ui";
import { VoiceWorkspace } from "@/features/voice/voice-workspace";

export const metadata: Metadata = { title: "AI Call Machine" };

export default function Page() {
  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "AI Call Machine" }]}
        title="AI Call Machine"
        description="The real-time AI voice engine: provider readiness, measured latency and every AI call session."
        actions={
          <Link
            href="/voice/lab"
            className="inline-flex h-9 items-center rounded-[var(--radius-sm)] border border-panel-border px-3 text-sm font-medium hover:bg-panel-sunken"
          >
            Open Voice Lab
          </Link>
        }
      />
      <VoiceWorkspace />
    </div>
  );
}
