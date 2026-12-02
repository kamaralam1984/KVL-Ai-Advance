import type { Metadata } from "next";
import { Suspense } from "react";

import { PageHeader, Skeleton } from "@/components/ui";
import { TestingLab } from "@/features/testing-lab/testing-lab";

export const metadata: Metadata = { title: "Testing Lab" };

export default function Page() {
  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "Testing Lab" }]}
        title="AI Call Testing Lab"
        description="Simulate, inspect and evaluate AI agents before they reach callers. Test sessions never place calls or change CRM data."
      />
      <Suspense fallback={<Skeleton className="h-64" />}>
        <TestingLab />
      </Suspense>
    </div>
  );
}
