import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { MyVoiceStudio } from "@/features/voice-studio/my-voice";

export const metadata: Metadata = { title: "My voice" };

export default async function Page({ params }: { params: Promise<{ projectId: string }> }) {
  const { projectId } = await params;
  return (
    <div className="mx-auto flex max-w-[1200px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[
          { label: "Voice Studio", href: "/voice-studio?tab=my-voice" },
          { label: "My voice" },
        ]}
        title="My voice"
        description="Record your own voice for a free self-hosted voice: consent first, then the script line by line. Only you can record or download your voice."
      />
      <MyVoiceStudio projectId={projectId} />
    </div>
  );
}
