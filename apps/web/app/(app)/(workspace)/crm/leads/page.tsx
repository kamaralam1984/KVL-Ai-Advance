import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { CrmNav } from "@/features/crm/crm-nav";
import { LeadTable } from "@/features/crm/lead-table";

export const metadata: Metadata = { title: "Leads" };

export default function Page() {
  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "CRM", href: "/crm" }, { label: "Leads" }]}
        title="Leads"
        description="Search, filter, assign and manage every lead in this workspace."
      />
      <CrmNav />
      <LeadTable />
    </div>
  );
}
