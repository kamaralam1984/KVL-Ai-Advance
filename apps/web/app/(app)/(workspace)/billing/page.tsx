import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { BillingHome } from "@/features/billing/billing";

export const metadata: Metadata = { title: "Billing" };

export default function Page() {
  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "Billing" }]}
        title="Billing & plans"
        description="Plan, live usage, invoices and payments. Limits are enforced by the server; nothing here is simulated."
      />
      <BillingHome />
    </div>
  );
}
