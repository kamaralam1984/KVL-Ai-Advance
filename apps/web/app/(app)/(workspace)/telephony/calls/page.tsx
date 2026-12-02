import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { TelephonyNav } from "@/features/telephony/telephony-nav";
import { CallList } from "@/features/telephony/call-list";

export const metadata: Metadata = { title: "Calls" };

export default function Page() {
  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "Telecom", href: "/telephony" }, { label: "Calls" }]}
        title="Calls"
        description="Every call sent to a provider, with its real status from provider events."
      />
      <TelephonyNav />
      <CallList />
    </div>
  );
}
