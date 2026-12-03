import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { ProfileBuilder } from "@/features/voice-studio/profile-builder";

export const metadata: Metadata = { title: "Voice profile" };

export default async function Page({ params }: { params: Promise<{ profileId: string }> }) {
  const { profileId } = await params;
  return (
    <div className="flex w-full flex-col gap-4">
      <PageHeader
        breadcrumbs={[
          { label: "Voice Studio", href: "/voice-studio" },
          { label: "Profiles", href: "/voice-studio?tab=profiles" },
          { label: "Profile" },
        ]}
        title="Voice profile"
        description="Voice, controls, phone compatibility, preview and versions. Published versions are immutable."
      />
      <ProfileBuilder profileId={profileId} />
    </div>
  );
}
