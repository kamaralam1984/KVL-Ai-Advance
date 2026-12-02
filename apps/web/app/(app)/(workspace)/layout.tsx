import { redirect } from "next/navigation";
import type { ReactNode } from "react";

import { WorkspaceSuspended } from "@/features/tenants/workspace-suspended";
import { getServerSession } from "@/lib/auth/server";

/**
 * Pages that operate on workspace data require an active, valid workspace.
 * The API re-validates membership on every request; this layout only routes
 * the user to the right place.
 */
export default async function WorkspaceLayout({ children }: { children: ReactNode }) {
  const session = await getServerSession();
  if (session.status !== "authenticated") return children; // parent layout handles auth
  const tenant = session.me.active_tenant;
  if (!tenant) redirect("/workspaces");
  if (tenant.status !== "active") return <WorkspaceSuspended name={tenant.name} />;
  // Keyed by workspace: switching remounts everything below, dropping any client state.
  return <div key={tenant.id}>{children}</div>;
}
