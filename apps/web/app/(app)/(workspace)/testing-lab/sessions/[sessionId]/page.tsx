import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { SessionConsole } from "@/features/testing-lab/session-console";

export const metadata: Metadata = { title: "Test session" };

export default async function Page({ params }: { params: Promise<{ sessionId: string }> }) {
  const { sessionId } = await params;
  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "Testing Lab", href: "/testing-lab" }, { label: "Test session" }]}
        title="Test session"
        description="A simulation of the agent's published (or frozen draft) configuration. Nothing here reaches a real caller."
      />
      <SessionConsole sessionId={sessionId} />
    </div>
  );
}
