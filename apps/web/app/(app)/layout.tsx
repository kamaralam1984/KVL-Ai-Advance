import { redirect } from "next/navigation";
import type { ReactNode } from "react";

import { AppShell } from "@/components/shell/app-shell";
import { SessionUnavailable } from "@/features/auth/session-unavailable";
import { currentPath, getServerSession } from "@/lib/auth/server";

import { AppProviders } from "./providers";

export default async function AppLayout({ children }: { children: ReactNode }) {
  const session = await getServerSession();
  if (session.status === "anonymous") {
    redirect(`/login?reason=expired&next=${encodeURIComponent(await currentPath())}`);
  }
  if (session.status === "unavailable") {
    return <SessionUnavailable />;
  }
  return (
    <AppProviders me={session.me}>
      <AppShell>{children}</AppShell>
    </AppProviders>
  );
}
