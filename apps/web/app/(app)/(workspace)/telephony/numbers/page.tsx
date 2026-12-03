import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { TelephonyNav } from "@/features/telephony/telephony-nav";
import { NumberList } from "@/features/telephony/number-list";

export const metadata: Metadata = { title: "Phone numbers" };

export default function Page() {
  return (
    <div className="flex w-full flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "Telecom", href: "/telephony" }, { label: "Phone numbers" }]}
        title="Phone numbers"
        description="Numbers synced from your provider accounts and which ones may be used for calls."
      />
      <TelephonyNav />
      <NumberList />
    </div>
  );
}
