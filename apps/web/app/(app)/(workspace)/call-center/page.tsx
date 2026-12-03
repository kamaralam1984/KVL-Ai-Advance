import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { CallCenter } from "@/features/call-center/call-center";

export const metadata: Metadata = { title: "Call center" };

export default function Page() {
  return (
    <div className="flex w-full flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "Call center" }]}
        title="Call center"
        description="Human agents take queue calls: presence, offers, live call, wrap-up and supervision. Every status and wait time comes from the system."
      />
      <CallCenter />
    </div>
  );
}
