import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { SessionDetail } from "@/features/voice/session-detail";

export const metadata: Metadata = { title: "AI call session" };

export default async function Page({ params }: { params: Promise<{ sessionId: string }> }) {
  const { sessionId } = await params;
  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "AI Call Machine", href: "/voice" }, { label: "Session" }]}
        title="AI call session"
        description="State, timeline and measured latency. Transcripts appear only when stored and permitted."
      />
      <SessionDetail sessionId={sessionId} />
    </div>
  );
}
