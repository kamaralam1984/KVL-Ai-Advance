import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { WorkflowBuilder } from "@/features/workflows/builder";

export const metadata: Metadata = { title: "Workflow builder" };

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return (
    <div className="mx-auto flex max-w-[1600px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "Workflows", href: "/workflows" }, { label: "Builder" }]}
        title="Workflow builder"
        description="Drafts autosave. Publishing creates a new immutable version; running executions finish on the version they started with."
      />
      <WorkflowBuilder id={id} />
    </div>
  );
}
