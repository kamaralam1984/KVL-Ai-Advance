import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { ScenarioEditor } from "@/features/testing-lab/scenario-editor";

export const metadata: Metadata = { title: "Scenario" };

export default async function Page({ params }: { params: Promise<{ scenarioId: string }> }) {
  const { scenarioId } = await params;
  return (
    <div className="flex w-full flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "Testing Lab", href: "/testing-lab" }, { label: "Scenario" }]}
        title="Scenario"
        description="A reusable caller script with expected behaviour. Every save creates an immutable version."
      />
      <ScenarioEditor scenarioId={scenarioId} />
    </div>
  );
}
