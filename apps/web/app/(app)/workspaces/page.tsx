import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { WorkspaceList } from "@/features/tenants/workspace-list";

export const metadata: Metadata = { title: "Workspaces" };

export default function WorkspacesPage() {
  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "KVL AI CALL", href: "/control-center" }, { label: "Workspaces" }]}
        title="Workspaces"
        description="Each workspace is a separate business with its own members, settings and data."
      />
      <WorkspaceList />
    </div>
  );
}
