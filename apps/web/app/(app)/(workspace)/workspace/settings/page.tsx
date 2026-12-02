import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { WorkspaceSettings } from "@/features/tenants/workspace-settings";

export const metadata: Metadata = { title: "Workspace settings" };

export default function WorkspaceSettingsPage() {
  return (
    <div className="mx-auto flex max-w-[1180px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[
          { label: "KVL AI CALL", href: "/control-center" },
          { label: "Workspace settings" },
        ]}
        title="Workspace settings"
        description="Profile, members, invitations, roles and audit history for the current workspace."
      />
      <WorkspaceSettings />
    </div>
  );
}
