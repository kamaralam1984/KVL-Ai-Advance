import type { Metadata } from "next";
import { Suspense } from "react";

import { PageHeader, Skeleton } from "@/components/ui";
import { ProviderDetail } from "@/features/telephony/provider-detail";
import { TelephonyNav } from "@/features/telephony/telephony-nav";

export const metadata: Metadata = { title: "Provider" };

export default async function Page({ params }: { params: Promise<{ providerId: string }> }) {
  const { providerId } = await params;
  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "Telecom", href: "/telephony" }, { label: "Provider" }]}
        title="Provider"
        description="Connection status, credentials, diagnostics and provider events."
      />
      <TelephonyNav />
      <Suspense fallback={<Skeleton className="h-96" />}>
        <ProviderDetail providerId={providerId} />
      </Suspense>
    </div>
  );
}
