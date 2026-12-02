import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { NewLead } from "@/features/crm/new-lead";

export const metadata: Metadata = { title: "New lead" };

export default function NewLeadPage() {
  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-4">
      <PageHeader
        breadcrumbs={[
          { label: "CRM", href: "/crm" },
          { label: "Leads", href: "/crm/leads" },
          { label: "New lead" },
        ]}
        title="New lead"
        description="Only a name, phone, email or company is required."
      />
      <NewLead />
    </div>
  );
}
