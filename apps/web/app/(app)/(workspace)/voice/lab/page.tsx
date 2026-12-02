import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { VoiceLab } from "@/features/voice-lab/voice-lab";

export const metadata: Metadata = { title: "Voice Lab" };

export default function Page() {
  return (
    <div className="mx-auto flex max-w-[1100px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "AI Call Machine", href: "/voice" }, { label: "Voice Lab" }]}
        title="Voice Lab"
        description="Design a voice live: templates, pitch, auto-tune, EQ, compression, warmth and room, with real meters and in-browser recording. Audio never leaves this browser; recordings stay in this tab until you download them."
      />
      <VoiceLab />
    </div>
  );
}
