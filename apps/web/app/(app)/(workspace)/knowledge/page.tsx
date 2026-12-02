import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { KnowledgeWorkspace } from "@/features/knowledge/knowledge-workspace";

export const metadata: Metadata = { title: "AI Brain" };

export default function Page() {
  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "AI Brain" }]}
        title="AI Brain (Knowledge)"
        description="Approved business knowledge that AI calls may cite. Only ready documents in collections you can use are searched."
      />
      <KnowledgeWorkspace />
    </div>
  );
}
