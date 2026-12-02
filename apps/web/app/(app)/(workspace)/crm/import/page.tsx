import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { CrmNav } from "@/features/crm/crm-nav";
import { ImportWizard } from "@/features/crm/import-wizard";

export const metadata: Metadata = { title: "Import leads" };

export default function Page() {
  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "CRM", href: "/crm" }, { label: "Import leads" }]}
        title="Import leads"
        description="Bring leads in from CSV or Excel with validation and duplicate checks."
      />
      <CrmNav />
      <ImportWizard />
    </div>
  );
}
