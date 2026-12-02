"use client";

import {
  Bot,
  Brain,
  FileUp,
  KeyRound,
  Megaphone,
  Phone,
  PhoneForwarded,
  ScrollText,
  Settings2,
  UserPlus,
  UserRoundPlus,
  Zap,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";

import { Panel } from "@/components/ui";
import { useAuth } from "@/features/auth/auth-provider";

interface Action {
  label: string;
  icon: LucideIcon;
  href: string;
  /** Workspace permission required (checked again by the API). */
  perm?: string;
}

const ACTIONS: Action[] = [
  {
    label: "Invite team member",
    icon: UserPlus,
    href: "/workspace/settings?tab=invitations",
    perm: "tenant.members.invite",
  },
  {
    label: "Workspace settings",
    icon: Settings2,
    href: "/workspace/settings",
    perm: "tenant.settings.read",
  },
  {
    label: "View audit log",
    icon: ScrollText,
    href: "/workspace/settings?tab=audit",
    perm: "tenant.audit.read",
  },
  { label: "Account security", icon: KeyRound, href: "/account/security" },
  { label: "Add lead", icon: UserRoundPlus, href: "/crm/leads/new", perm: "crm.leads.create" },
  { label: "Import leads", icon: FileUp, href: "/crm/import", perm: "crm.leads.import" },
  {
    label: "Connect phone number",
    icon: PhoneForwarded,
    href: "/telephony/providers/new",
    perm: "telephony.providers.manage",
  },
  { label: "Open dialer", icon: Phone, href: "/dialer", perm: "dialer.view" },
  { label: "Train AI Brain", icon: Brain, href: "/knowledge", perm: "kb.manage" },
  { label: "Create AI agent", icon: Bot, href: "/agents", perm: "agents.manage" },
  { label: "Create campaign", icon: Megaphone, href: "/campaigns", perm: "campaigns.manage" },
];

const tile =
  "flex min-h-11 items-center gap-2.5 rounded-[var(--radius-sm)] border px-3 py-2 text-left text-[13px] font-medium";

export function QuickActionsPanel() {
  const { canTenant } = useAuth();
  // Hidden when the role lacks permission (the API checks again).
  const visible = ACTIONS.filter((a) => !a.perm || canTenant(a.perm));
  return (
    <Panel title="Quick actions" icon={<Zap size={16} />}>
      <ul className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        {visible.map((a) => {
          const Icon = a.icon;
          return (
            <li key={a.label}>
              <Link
                href={a.href}
                className={`${tile} border-panel-border hover:border-primary/50 hover:bg-primary/5`}
              >
                <Icon size={16} aria-hidden="true" className="shrink-0 text-primary" />
                {a.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </Panel>
  );
}
