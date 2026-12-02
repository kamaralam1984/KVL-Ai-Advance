"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { useAuth } from "@/features/auth/auth-provider";
import { cn } from "@/lib/utilities/cn";

const ITEMS = [
  { href: "/crm", label: "Overview", perm: "crm.leads.read", exact: true },
  { href: "/crm/leads", label: "Leads", perm: "crm.leads.read" },
  { href: "/crm/import", label: "Import", perm: "crm.leads.import" },
  { href: "/crm/settings", label: "Tags & fields", perm: "crm.leads.read" },
];

export function CrmNav() {
  const pathname = usePathname();
  const { canTenant } = useAuth();
  return (
    <nav
      aria-label="CRM sections"
      className="flex gap-1 overflow-x-auto border-b border-shell-border"
    >
      {ITEMS.filter((i) => canTenant(i.perm)).map((i) => {
        const active = i.exact ? pathname === i.href : pathname.startsWith(i.href);
        return (
          <Link
            key={i.href}
            href={i.href}
            aria-current={active ? "page" : undefined}
            className={cn(
              "-mb-px border-b-2 px-3 py-2 text-sm font-medium whitespace-nowrap",
              active
                ? "border-secondary text-shell-text"
                : "border-transparent text-shell-muted hover:text-shell-text",
            )}
          >
            {i.label}
          </Link>
        );
      })}
    </nav>
  );
}
