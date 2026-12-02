import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { CampaignWorkspace } from "@/features/campaigns/campaign-workspace";

export const metadata: Metadata = { title: "Campaign" };

export default async function Page({ params }: { params: Promise<{ campaignId: string }> }) {
  const { campaignId } = await params;
  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "Campaigns", href: "/campaigns?tab=list" }, { label: "Campaign" }]}
        title="Campaign"
        description="Configure, snapshot the audience, validate and request approval. Approval applies to an immutable version."
      />
      <CampaignWorkspace campaignId={campaignId} />
    </div>
  );
}
