"use client";

import { useCallback, useMemo } from "react";

import { useAuth } from "@/features/auth/auth-provider";
import { api } from "@/lib/api/client";

import { useResource } from "./use-resource";

/** CRM API bound to the active workspace + shared lookups (assignees, tags, custom fields). */
export function useCrm() {
  const { tenant } = useAuth();
  const tid = tenant?.id ?? null;
  const crm = useMemo(() => (tid ? api.crm(tid) : null), [tid]);
  const assignees = useResource(
    tid && `${tid}:assignees`,
    useCallback((s: AbortSignal) => crm!.assignees({ signal: s }), [crm]),
  );
  const tags = useResource(
    tid && `${tid}:tags`,
    useCallback((s: AbortSignal) => crm!.tags({ signal: s }), [crm]),
  );
  const fields = useResource(
    tid && `${tid}:fields`,
    useCallback((s: AbortSignal) => crm!.fields({ signal: s }), [crm]),
  );
  return { tid, crm, assignees, tags, fields };
}
