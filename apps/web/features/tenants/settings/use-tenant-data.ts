"use client";

import { useCallback, useEffect, useState } from "react";

import { useAuth } from "@/features/auth/auth-provider";
import { describeError } from "@/features/auth/schemas";

/** Loads data for the active workspace; refetches on demand. */
export function useTenantData<T>(load: (tenantId: string) => Promise<T>) {
  const { tenant, handleAuthError } = useAuth();
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const tenantId = tenant?.id;

  const reload = useCallback(async () => {
    if (!tenantId) return;
    setError(null);
    try {
      setData(await load(tenantId));
    } catch (err) {
      if (!handleAuthError(err)) setError(describeError(err));
    }
  }, [tenantId, load, handleAuthError]);

  useEffect(() => {
    const id = setTimeout(() => void reload(), 0);
    return () => clearTimeout(id);
  }, [reload]);

  return { data, error, reload, setData, tenantId };
}
