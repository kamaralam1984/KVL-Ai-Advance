import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { AgentList } from "@/features/agents/agent-list";

export const metadata: Metadata = { title: "AI Agents" };

export default function Page() {
  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "AI Agents" }]}
        title="AI Agents"
        description="Who your AI caller is and how it behaves. Drafts are private; published versions are what calls use."
      />
      <AgentList />
    </div>
  );
}
