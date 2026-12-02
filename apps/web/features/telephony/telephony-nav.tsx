"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { useAuth } from "@/features/auth/auth-provider";
import { cn } from "@/lib/utilities/cn";

const ITEMS = [
  { href: "/telephony", label: "Providers", perm: "telephony.providers.view", exact: true },
  { href: "/telephony/numbers", label: "Numbers", perm: "telephony.numbers.view" },
  { href: "/telephony/calls", label: "Calls", perm: "telephony.calls.view" },
];

export function TelephonyNav() {
  const pathname = usePathname();
  const { canTenant } = useAuth();
  return (
    <nav
      aria-label="Telecom sections"
      className="flex gap-1 overflow-x-auto border-b border-shell-border"
    >
      {ITEMS.filter((i) => canTenant(i.perm)).map((i) => {
        const active = i.exact
          ? pathname === i.href || pathname.startsWith("/telephony/providers")
          : pathname.startsWith(i.href);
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
