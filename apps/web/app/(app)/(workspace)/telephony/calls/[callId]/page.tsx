import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { CallDetail } from "@/features/telephony/call-detail";
import { TelephonyNav } from "@/features/telephony/telephony-nav";

export const metadata: Metadata = { title: "Call" };

export default async function Page({ params }: { params: Promise<{ callId: string }> }) {
  const { callId } = await params;
  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[
          { label: "Telecom", href: "/telephony" },
          { label: "Calls", href: "/telephony/calls" },
          { label: "Call" },
        ]}
        title="Call"
        description="Status comes only from the provider — never assumed."
      />
      <TelephonyNav />
      <CallDetail callId={callId} />
    </div>
  );
}
