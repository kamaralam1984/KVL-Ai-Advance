import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { WorkflowsHome } from "@/features/workflows/workflows";

export const metadata: Metadata = { title: "Workflows" };

export default function Page() {
  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "Workflows" }]}
        title="Workflows"
        description="Automate follow-ups across CRM, calls, call center and call intelligence. Every action keeps the existing consent, DNC and permission rules."
      />
      <WorkflowsHome />
    </div>
  );
}
