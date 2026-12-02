import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { OperationsConsole } from "@/features/operations/operations";

export const metadata: Metadata = { title: "Operations" };

export default function Page() {
  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "KVL AI CALL", href: "/control-center" }, { label: "Operations" }]}
        title="Security & operations"
        description="Platform health, security findings, incidents, backups, releases and the launch checklist. Every status is measured or backed by recorded evidence."
      />
      <OperationsConsole />
    </div>
  );
}
