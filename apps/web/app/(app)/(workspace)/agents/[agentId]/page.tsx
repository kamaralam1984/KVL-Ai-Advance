import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { AgentBuilder } from "@/features/agents/agent-builder";

export const metadata: Metadata = { title: "Agent builder" };

export default async function Page({ params }: { params: Promise<{ agentId: string }> }) {
  const { agentId } = await params;
  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "AI Agents", href: "/agents" }, { label: "Builder" }]}
        title="Agent builder"
        description="Configure, validate, preview and publish. Platform rules (disclosure, opt-out, consent) always apply."
      />
      <AgentBuilder agentId={agentId} />
    </div>
  );
}
