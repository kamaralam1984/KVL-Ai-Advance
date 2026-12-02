import type { Metadata } from "next";

import { AcceptInvitation } from "@/features/tenants/accept-invitation";

export const metadata: Metadata = { title: "Workspace invitation", referrer: "no-referrer" };

export default function AcceptInvitationPage() {
  return <AcceptInvitation />;
}
