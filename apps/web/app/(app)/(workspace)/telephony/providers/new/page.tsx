import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { ProviderForm } from "@/features/telephony/provider-form";

export const metadata: Metadata = { title: "Add provider" };

export default function Page() {
  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "Telecom", href: "/telephony" }, { label: "Add provider" }]}
        title="Add provider"
        description="Credentials are encrypted at rest and never shown again."
      />
      <ProviderForm />
    </div>
  );
}
