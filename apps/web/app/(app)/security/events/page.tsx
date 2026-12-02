import { ShieldAlert } from "lucide-react";
import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { PageHeader, Panel } from "@/components/ui";
import { SecurityEventsLog } from "@/features/account/security-events-log";
import { getServerSession } from "@/lib/auth/server";

export const metadata: Metadata = { title: "Security events" };

export default async function SecurityEventsPage() {
  // Server-side check for the page; the API independently enforces the permission.
  const session = await getServerSession();
  if (session.status !== "authenticated") redirect("/login?reason=expired&next=/security/events");
  const allowed = session.me.permissions.includes("security.events.read");
  return (
    <div className="mx-auto flex max-w-[1180px] flex-col gap-4">
      <PageHeader
        breadcrumbs={[
          { label: "KVL AI CALL", href: "/control-center" },
          { label: "Security events" },
        ]}
        title="Security events"
        description="Audit trail of sign-ins, password changes, session revocations and role changes across all users."
      />
      {allowed ? (
        <SecurityEventsLog />
      ) : (
        <Panel>
          <div role="alert" className="flex flex-col items-center gap-2 py-10 text-center">
            <ShieldAlert aria-hidden="true" className="text-warning-ink" size={26} />
            <p className="text-sm font-semibold">You don’t have access to security events</p>
            <p className="max-w-md text-[13px] text-panel-muted">
              This log requires the <code className="font-mono">security.events.read</code>{" "}
              permission (owner or admin role). Ask an owner if you need access.
            </p>
          </div>
        </Panel>
      )}
    </div>
  );
}
