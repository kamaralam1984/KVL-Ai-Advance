import type { Metadata } from "next";

import { LeadProfile } from "@/features/crm/lead-profile";

export const metadata: Metadata = { title: "Lead" };

export default async function LeadPage({ params }: { params: Promise<{ leadId: string }> }) {
  const { leadId } = await params;
  return (
    <div className="w-full">
      <LeadProfile leadId={leadId} />
    </div>
  );
}
