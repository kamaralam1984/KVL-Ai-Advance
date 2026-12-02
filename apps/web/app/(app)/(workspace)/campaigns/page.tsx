import type { Metadata } from "next";
import { Suspense } from "react";

import { PageHeader, Skeleton } from "@/components/ui";
import { CampaignsHome } from "@/features/campaigns/campaigns-home";

export const metadata: Metadata = { title: "Campaigns" };

export default function Page() {
  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "Campaigns" }]}
        title="Campaign Manager"
        description="Who to contact, why, with which approved agent, under which rules and schedule. Campaigns do not place calls until the Phase 14 dialer exists."
      />
      <Suspense fallback={<Skeleton className="h-64" />}>
        <CampaignsHome />
      </Suspense>
    </div>
  );
}
