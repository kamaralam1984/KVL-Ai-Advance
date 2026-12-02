import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";
import { AccountSecurity } from "@/features/account/account-security";

export const metadata: Metadata = { title: "Account security" };

export default function AccountSecurityPage() {
  return (
    <div className="mx-auto flex max-w-[1180px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[
          { label: "KVL AI CALL", href: "/control-center" },
          { label: "Account security" },
        ]}
        title="Account security"
        description="Your profile, password, signed-in devices and recent security activity."
      />
      <AccountSecurity />
    </div>
  );
}
