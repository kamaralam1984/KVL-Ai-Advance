import {
  BarChart3,
  Bot,
  Brain,
  Cpu,
  FlaskConical,
  CreditCard,
  GitBranch,
  LayoutDashboard,
  Megaphone,
  Mic,
  Phone,
  PhoneCall,
  Radio,
  Settings,
  UserCog,
  Users,
  Voicemail,
  Workflow,
  type LucideIcon,
} from "lucide-react";

export type ModuleStatus = "available" | "planned";

export interface ModuleDef {
  slug: string;
  label: string;
  /** Short label for the top navigation bar. */
  shortLabel?: string;
  icon: LucideIcon;
  status: ModuleStatus;
  /** Route for available modules whose page does not live at `/<slug>`. */
  href?: string;
  /** Roadmap phase that delivers the module; null when not yet scheduled. */
  phase: number | null;
  summary: string;
}

/**
 * Single source of truth for product modules. Status/phase come from the master
 * roadmap (phase/KVL_AI_CALL_MASTER_ROADMAP.md §9). Planned modules render a
 * clearly labelled "planned" page — never a fake working screen.
 */
export const MODULES: readonly ModuleDef[] = [
  {
    slug: "control-center",
    label: "Control Center",
    icon: LayoutDashboard,
    status: "available",
    phase: 4,
    summary: "Operational overview of calls, campaigns and system health.",
  },
  {
    slug: "ai-call-machine",
    label: "AI Call Machine",
    icon: Cpu,
    status: "available",
    href: "/voice",
    phase: 8,
    summary: "Calling engines, provider connections, queue depth and engine diagnostics.",
  },
  {
    slug: "dialer",
    label: "Dialer (Manual)",
    icon: Phone,
    status: "available",
    href: "/dialer",
    phase: 7,
    summary: "Mobile-style dial pad, contact lookup, call controls and outcomes.",
  },
  {
    slug: "campaigns",
    label: "Campaign Manager",
    shortLabel: "Campaigns",
    icon: Megaphone,
    status: "available",
    href: "/campaigns",
    phase: 13,
    summary: "Create, schedule, launch and monitor compliant calling campaigns.",
  },
  {
    slug: "crm",
    label: "CRM & Leads",
    shortLabel: "CRM",
    icon: Users,
    status: "available",
    href: "/crm",
    phase: 5,
    summary: "Leads, contacts, companies, pipeline, imports and timelines.",
  },
  {
    slug: "ai-agents",
    label: "AI Agents",
    icon: Bot,
    status: "available",
    href: "/agents",
    phase: 10,
    summary: "AI caller profiles, personality, goals, guardrails and versions.",
  },
  {
    slug: "ai-brain",
    label: "AI Brain (Knowledge)",
    icon: Brain,
    status: "available",
    href: "/knowledge",
    phase: 9,
    summary: "Business knowledge, documents, FAQs and retrieval for AI callers.",
  },
  {
    slug: "voice-studio",
    label: "Voice Studio",
    icon: Mic,
    status: "available",
    href: "/voice-studio",
    phase: 11,
    summary: "Provider voice library, previews, pronunciation and voice assignment.",
  },
  {
    slug: "testing-lab",
    label: "Testing Lab",
    icon: FlaskConical,
    status: "available",
    href: "/testing-lab",
    phase: 12,
    summary: "Simulate, inspect and evaluate AI agents safely before real calls.",
  },
  {
    slug: "call-flow",
    label: "Call Flow & IVR",
    icon: GitBranch,
    status: "planned",
    phase: null,
    summary: "Visual call-flow and IVR routing builder.",
  },
  {
    slug: "automation",
    label: "Automation (Workflow)",
    shortLabel: "Automation",
    icon: Workflow,
    status: "available",
    href: "/workflows",
    phase: 17,
    summary: "Triggers, conditions and follow-up actions after calls.",
  },
  {
    slug: "call-recordings",
    label: "Call Intelligence",
    shortLabel: "Intelligence",
    icon: Voicemail,
    status: "available",
    href: "/intelligence",
    phase: 16,
    summary:
      "Transcripts, AI summaries with evidence, topics, quality reviews, search and coaching.",
  },
  {
    slug: "reports",
    label: "Analytics & Reports",
    shortLabel: "Reports",
    icon: BarChart3,
    status: "available",
    href: "/analytics",
    phase: 18,
    summary: "Call, campaign, agent and conversion reporting with exports.",
  },
  {
    slug: "telecom",
    label: "Telecom & Numbers",
    shortLabel: "Telecom",
    icon: Radio,
    status: "available",
    href: "/telephony",
    phase: 6,
    summary: "Telephony providers, numbers, routing, webhooks and diagnostics.",
  },
  {
    slug: "team",
    label: "Call Center",
    shortLabel: "Call center",
    icon: UserCog,
    status: "available",
    href: "/call-center",
    phase: 15,
    summary: "Human agents: queues, presence, live calls, wrap-up and supervision.",
  },
  {
    slug: "billing",
    label: "Billing & Plans",
    icon: CreditCard,
    status: "available",
    href: "/billing",
    phase: 19,
    summary: "Plans, usage metering, invoices and billing alerts.",
  },
  {
    slug: "settings",
    label: "Settings",
    icon: Settings,
    status: "available",
    href: "/workspace/settings",
    phase: 3,
    summary:
      "Workspace profile, members, invitations, roles and audit log. API keys and integrations arrive with their modules.",
  },
] as const;

/** Sidebar order follows the approved reference (AI Agents lives in the top bar). */
export const SIDEBAR_SLUGS = [
  "control-center",
  "ai-call-machine",
  "dialer",
  "campaigns",
  "crm",
  "ai-brain",
  "voice-studio",
  "call-flow",
  "automation",
  "call-recordings",
  "reports",
  "telecom",
  "team",
  "billing",
  "settings",
] as const;

export const TOPNAV_SLUGS = [
  "control-center",
  "campaigns",
  "crm",
  "ai-agents",
  "voice-studio",
  "automation",
  "reports",
] as const;

export function getModule(slug: string): ModuleDef | undefined {
  return MODULES.find((m) => m.slug === slug);
}

export function moduleHref(m: ModuleDef): string {
  if (m.status !== "available") return `/modules/${m.slug}`;
  return m.href ?? `/${m.slug}`;
}

export function phaseLabel(m: ModuleDef): string {
  return m.phase === null ? "Not yet scheduled" : `Phase ${m.phase}`;
}

export function pick(slugs: readonly string[]): ModuleDef[] {
  return slugs.map((s) => getModule(s)).filter((m): m is ModuleDef => Boolean(m));
}

export { PhoneCall as BrandIcon };
