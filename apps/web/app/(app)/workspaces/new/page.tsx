import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { CreateWorkspaceWizard } from "@/features/tenants/create-workspace-wizard";

export const metadata: Metadata = { title: "Create workspace" };

export default function NewWorkspacePage() {
  return (
    <div className="mx-auto flex max-w-2xl flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "Workspaces", href: "/workspaces" }, { label: "Create workspace" }]}
        title="Create a workspace"
        description="Set up your business on KVL AI CALL. You can change these details later in settings."
      />
      <CreateWorkspaceWizard />
    </div>
  );
}
