"use client";

import { useMemo } from "react";

import { useAuth } from "@/features/auth/auth-provider";
import { api } from "@/lib/api/client";

/** Telephony API bound to the active workspace + permission flags (server enforces too). */
export function useTelephony() {
  const { tenant, canTenant } = useAuth();
  const tid = tenant?.id ?? null;
  const tel = useMemo(() => (tid ? api.telephony(tid) : null), [tid]);
  return {
    tid,
    tel,
    can: {
      viewProviders: canTenant("telephony.providers.view"),
      manageProviders: canTenant("telephony.providers.manage"),
      testProviders: canTenant("telephony.providers.test"),
      activateProviders: canTenant("telephony.providers.activate"),
      viewNumbers: canTenant("telephony.numbers.view"),
      manageNumbers: canTenant("telephony.numbers.manage"),
      viewCalls: canTenant("telephony.calls.view"),
      placeCalls: canTenant("telephony.calls.initiate"),
      hangup: canTenant("telephony.calls.hangup"),
      disableProviders: canTenant("telephony.providers.disable"),
      diagnostics: canTenant("telephony.diagnostics.view"),
      replay: canTenant("telephony.webhooks.replay"),
    },
  };
}
