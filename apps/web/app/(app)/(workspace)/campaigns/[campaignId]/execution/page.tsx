import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { ExecutionConsole } from "@/features/execution/execution-console";

export const metadata: Metadata = { title: "Campaign execution" };

export default async function Page({ params }: { params: Promise<{ campaignId: string }> }) {
  const { campaignId } = await params;
  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[
          { label: "Campaigns", href: "/campaigns?tab=list" },
          { label: "Campaign", href: `/campaigns/${campaignId}` },
          { label: "Execution" },
        ]}
        title="Campaign execution"
        description="Dry run, start and control the auto dialer for this approved campaign. Every contact is re-checked right before each call."
      />
      <ExecutionConsole campaignId={campaignId} />
    </div>
  );
}
