import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { TelephonyNav } from "@/features/telephony/telephony-nav";
import { ProviderList } from "@/features/telephony/provider-list";

export const metadata: Metadata = { title: "Telephony providers" };

export default function Page() {
  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "Telecom", href: "/telephony" }, { label: "Telephony providers" }]}
        title="Telephony providers"
        description="Connect carrier accounts, verify them and control which one is used for calling."
      />
      <TelephonyNav />
      <ProviderList />
    </div>
  );
}
