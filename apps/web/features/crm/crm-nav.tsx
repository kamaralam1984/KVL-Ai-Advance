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
    <nav aria-label="CRM sections" className="kvl-tabplate flex overflow-x-auto">
      {ITEMS.filter((i) => canTenant(i.perm)).map((i) => {
        const active = i.exact ? pathname === i.href : pathname.startsWith(i.href);
        return (
          <Link
            key={i.href}
            href={i.href}
            aria-current={active ? "page" : undefined}
            className={cn(
              "kvl-tab px-3 py-1.5 text-sm font-medium whitespace-nowrap",
              active
                ? "font-semibold"
                : "text-shell-muted hover:bg-shell-elevated hover:text-shell-text",
            )}
          >
            {i.label}
          </Link>
        );
      })}
    </nav>
  );
}
