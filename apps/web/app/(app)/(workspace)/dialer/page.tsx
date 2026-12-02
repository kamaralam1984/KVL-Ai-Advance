import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { DialerWorkspace } from "@/features/dialer/dialer-workspace";

export const metadata: Metadata = { title: "Dialer" };

export default function Page() {
  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "Dialer" }]}
        title="Dialer"
        description="Manual calling: look up a lead, dial, talk, and record the outcome. Every status comes from the provider."
      />
      <DialerWorkspace />
    </div>
  );
}
