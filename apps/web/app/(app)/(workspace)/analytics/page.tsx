import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { AnalyticsHome } from "@/features/analytics/analytics";

export const metadata: Metadata = { title: "Analytics" };

export default function Page() {
  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "Analytics" }]}
        title="Analytics & reports"
        description="Every number comes from the platform's own records with a stated definition and period. Nothing is estimated."
      />
      <AnalyticsHome />
    </div>
  );
}
