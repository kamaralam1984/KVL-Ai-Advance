"use client";

import { useMemo } from "react";

import { useAuth } from "@/features/auth/auth-provider";
import { api } from "@/lib/api/client";

/** Dialer API bound to the active workspace + permission flags (the API enforces too). */
export function useDialer() {
  const { tenant, canTenant } = useAuth();
  const tid = tenant?.id ?? null;
  const dialer = useMemo(() => (tid ? api.dialer(tid) : null), [tid]);
  return {
    tid,
    dialer,
    can: {
      view: canTenant("dialer.view"),
      call: canTenant("dialer.use") && canTenant("telephony.calls.initiate"),
      search: canTenant("dialer.search_contacts") && canTenant("crm.leads.read"),
      recent: canTenant("dialer.view_recent_calls"),
      allCalls: canTenant("telephony.calls.view"),
      favorites: canTenant("dialer.manage_favorites"),
      addNotes: canTenant("dialer.add_call_notes"),
      disposition: canTenant("dialer.set_disposition"),
      followUp: canTenant("dialer.create_follow_up"),
      hangup: canTenant("telephony.calls.hangup"),
      manageProviders: canTenant("telephony.providers.manage"),
    },
  };
}
