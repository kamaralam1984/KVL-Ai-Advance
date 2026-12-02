import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { CrmNav } from "@/features/crm/crm-nav";
import { CrmOverview } from "@/features/crm/crm-overview";

export const metadata: Metadata = { title: "CRM overview" };

export default function Page() {
  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "CRM", href: "/crm" }, { label: "CRM overview" }]}
        title="CRM overview"
        description="Your workspace's leads at a glance."
      />
      <CrmNav />
      <CrmOverview />
    </div>
  );
}
