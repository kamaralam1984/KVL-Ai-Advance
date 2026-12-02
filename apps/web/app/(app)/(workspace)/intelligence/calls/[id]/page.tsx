import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { CallDetail } from "@/features/intelligence/call-detail";

export const metadata: Metadata = { title: "Call analysis" };

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return (
    <div className="mx-auto flex max-w-[1600px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "Call intelligence", href: "/intelligence" }, { label: "Call" }]}
        title="Call analysis"
        description="Every AI claim links to the transcript lines it is based on. Unverified items are marked."
      />
      <CallDetail callId={id} />
    </div>
  );
}
