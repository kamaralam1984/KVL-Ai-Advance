import type { Metadata } from "next";
import { Suspense } from "react";

import { PageHeader, Skeleton } from "@/components/ui";
import { VoiceStudio } from "@/features/voice-studio/voice-studio";

export const metadata: Metadata = { title: "Voice Studio" };

export default function Page() {
  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "Voice Studio" }]}
        title="Voice Studio"
        description="Pick provider or self-hosted voices, tune what the engine supports, preview, and publish voice profiles your AI agents can use. My voice: record your own voice (with consent) to train a free self-hosted voice. No cloning of other people."
      />
      <Suspense fallback={<Skeleton className="h-64" />}>
        <VoiceStudio />
      </Suspense>
    </div>
  );
}
