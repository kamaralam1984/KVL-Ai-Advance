"use client";

import { useMemo } from "react";

import { useAuth } from "@/features/auth/auth-provider";
import { api } from "@/lib/api/client";

/** Knowledge-base API bound to the active workspace + permission flags (server enforces too). */
export function useKnowledge() {
  const { tenant, canTenant } = useAuth();
  const tid = tenant?.id ?? null;
  const kb = useMemo(() => (tid ? api.knowledge(tid) : null), [tid]);
  return {
    tid,
    kb,
    can: {
      view: canTenant("kb.view"),
      manage: canTenant("kb.manage"),
      diagnostics: canTenant("kb.diagnostics"),
    },
  };
}
