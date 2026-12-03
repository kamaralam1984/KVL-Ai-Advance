import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { BillingHome } from "@/features/billing/billing";

export const metadata: Metadata = { title: "Billing" };

export default function Page() {
  return (
    <div className="flex w-full flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "Billing" }]}
        title="Billing & plans"
        description="Plan, live usage, invoices and payments. Limits are enforced by the server; nothing here is simulated."
      />
      <BillingHome />
    </div>
  );
}
