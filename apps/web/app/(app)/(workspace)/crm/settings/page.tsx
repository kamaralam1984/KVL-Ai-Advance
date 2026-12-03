import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { CrmNav } from "@/features/crm/crm-nav";
import { CrmSettings } from "@/features/crm/crm-settings";

export const metadata: Metadata = { title: "Tags & fields" };

export default function Page() {
  return (
    <div className="flex w-full flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "CRM", href: "/crm" }, { label: "Tags & fields" }]}
        title="Tags & fields"
        description="Organise leads with tags and capture extra details with custom fields."
      />
      <CrmNav />
      <CrmSettings />
    </div>
  );
}
