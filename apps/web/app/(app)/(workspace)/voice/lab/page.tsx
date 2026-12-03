import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { VoiceLab } from "@/features/voice-lab/voice-lab";

export const metadata: Metadata = { title: "Voice Lab" };

export default function Page() {
  return (
    <div className="flex w-full flex-col gap-3">
      <PageHeader
        breadcrumbs={[{ label: "AI Call Machine", href: "/voice" }, { label: "Voice Lab" }]}
        title="Voice Lab"
        description="Design a voice live with real meters and in-browser recording. Audio never leaves this browser; recordings stay in this tab until you download them."
      />
      <VoiceLab />
    </div>
  );
}
