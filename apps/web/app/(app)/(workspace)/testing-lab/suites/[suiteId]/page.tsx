import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { SuiteView } from "@/features/testing-lab/suite-view";

export const metadata: Metadata = { title: "Test suite" };

export default async function Page({ params }: { params: Promise<{ suiteId: string }> }) {
  const { suiteId } = await params;
  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "Testing Lab", href: "/testing-lab" }, { label: "Test suite" }]}
        title="Test suite"
        description="Run a set of scenarios against one immutable agent version."
      />
      <SuiteView suiteId={suiteId} />
    </div>
  );
}
