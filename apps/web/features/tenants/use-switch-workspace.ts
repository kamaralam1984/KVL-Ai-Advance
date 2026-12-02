"use client";

import { hardNavigate } from "@/lib/utilities/hard-navigate";
import { useCallback, useState } from "react";

import { useToast } from "@/components/ui";
import { useAuth } from "@/features/auth/auth-provider";
import { describeError } from "@/features/auth/schemas";
import { api } from "@/lib/api/client";

/**
 * Server-side switch, then a FULL page load: every piece of client state and
 * every in-flight request from the previous workspace is discarded, so no
 * workspace data can survive the switch.
 */
export function useSwitchWorkspace() {
  const { handleAuthError } = useAuth();
  const { notify } = useToast();
  const [switching, setSwitching] = useState<string | null>(null);

  const switchTo = useCallback(
    async (tenantId: string, destination = "/control-center") => {
      setSwitching(tenantId);
      try {
        await api.switchTenant(tenantId);
        hardNavigate(destination);
      } catch (err) {
        setSwitching(null);
        if (!handleAuthError(err)) {
          notify({
            tone: "error",
            title: "Couldn’t switch workspace",
            description: describeError(err),
          });
        }
      }
    },
    [handleAuthError, notify],
  );
  return { switchTo, switching };
}
