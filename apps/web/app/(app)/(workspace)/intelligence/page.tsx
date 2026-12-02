import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { Intelligence } from "@/features/intelligence/intelligence";

export const metadata: Metadata = { title: "Call intelligence" };

export default function Page() {
  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "Call intelligence" }]}
        title="Call intelligence"
        description="Transcripts, AI summaries with evidence, topics, quality reviews, search and coaching. AI output is labelled and never replaces a human decision."
      />
      <Intelligence />
    </div>
  );
}
