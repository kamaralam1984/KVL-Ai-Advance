"use client";

import { useSearchParams } from "next/navigation";
import { useState } from "react";

import { Tabs, type TabItem } from "@/components/ui";
import { useAuth } from "@/features/auth/auth-provider";

import { PrivacyTab } from "@/features/privacy/privacy-tab";

import { AuditTab } from "./settings/audit-tab";
import { DangerTab } from "./settings/danger-tab";
import { GeneralTab } from "./settings/general-tab";
import { InvitationsTab } from "./settings/invitations-tab";
import { MembersTab } from "./settings/members-tab";
import { RolesTab } from "./settings/roles-tab";

/** Tabs shown per workspace permission (UI only — every action is re-checked by the API). */
export function WorkspaceSettings() {
  const { canTenant } = useAuth();
  const all: (TabItem & { perm: string | null })[] = [
    { id: "general", label: "General", perm: "tenant.settings.read", content: <GeneralTab /> },
    { id: "members", label: "Members", perm: "tenant.members.read", content: <MembersTab /> },
    {
      id: "invitations",
      label: "Invitations",
      perm: "tenant.members.invite",
      content: <InvitationsTab />,
    },
    { id: "roles", label: "Roles", perm: "tenant.roles.read", content: <RolesTab /> },
    { id: "audit", label: "Audit log", perm: "tenant.audit.read", content: <AuditTab /> },
    { id: "privacy", label: "Privacy", perm: "privacy.manage", content: <PrivacyTab /> },
    { id: "membership", label: "Leave & archive", perm: null, content: <DangerTab /> },
  ];
  const items = all.filter((t) => t.perm === null || canTenant(t.perm));
  // `?tab=` deep links (e.g. from Control Center quick actions); ignored if not permitted.
  const requested = useSearchParams()?.get("tab");
  const [tab, setTab] = useState(
    items.find((t) => t.id === requested)?.id ?? items[0]?.id ?? "membership",
  );
  return (
    <Tabs
      label="Workspace settings sections"
      surface="shell"
      items={items}
      value={tab}
      onValueChange={setTab}
    />
  );
}
