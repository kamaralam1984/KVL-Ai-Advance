"use client";

import type { ReactNode } from "react";

import { ShellProvider } from "@/components/shell/shell-context";
import { ToastProvider } from "@/components/ui";
import { AuthProvider } from "@/features/auth/auth-provider";
import { SystemStatusProvider } from "@/features/system-status/system-status-provider";
import type { Me } from "@/lib/api/contracts";

export function AppProviders({ me, children }: { me: Me; children: ReactNode }) {
  return (
    <AuthProvider initialMe={me}>
      <ToastProvider>
        <SystemStatusProvider>
          <ShellProvider>{children}</ShellProvider>
        </SystemStatusProvider>
      </ToastProvider>
    </AuthProvider>
  );
}
