import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { RunView } from "@/features/testing-lab/suite-view";

export const metadata: Metadata = { title: "Suite run" };

export default async function Page({ params }: { params: Promise<{ runId: string }> }) {
  const { runId } = await params;
  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "Testing Lab", href: "/testing-lab" }, { label: "Suite run" }]}
        title="Suite run"
        description="Case results update as the worker completes them. Marked as simulation in every export."
      />
      <RunView runId={runId} />
    </div>
  );
}
