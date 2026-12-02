"use client";

import { usePathname, useRouter } from "next/navigation";
import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";

import { api, ApiError } from "@/lib/api/client";
import type { ActiveTenant, Me } from "@/lib/api/contracts";

interface AuthContextValue {
  me: Me;
  /** Active workspace (re-validated by the API on every request), or null. */
  tenant: ActiveTenant | null;
  /** UI convenience only: the API enforces every permission server-side. */
  can: (permission: string) => boolean;
  /** Workspace permission in the active workspace (UI convenience only). */
  canTenant: (permission: string) => boolean;
  setMe: (me: Me) => void;
  refresh: () => Promise<void>;
  signOut: () => Promise<void>;
  /** Call from catch blocks: redirects to sign-in when the session has ended. */
  handleAuthError: (err: unknown) => boolean;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({
  initialMe,
  children,
  client = api,
}: {
  initialMe: Me;
  children: ReactNode;
  client?: Pick<typeof api, "me" | "logout">;
}) {
  const [me, setMe] = useState(initialMe);
  const router = useRouter();
  const pathname = usePathname();

  const toLogin = useCallback(
    (reason: "expired" | "signed_out") => {
      const next = reason === "expired" ? `&next=${encodeURIComponent(pathname)}` : "";
      router.replace(`/login?reason=${reason}${next}`);
      router.refresh();
    },
    [pathname, router],
  );

  const handleAuthError = useCallback(
    (err: unknown) => {
      if (err instanceof ApiError && err.status === 401) {
        toLogin("expired");
        return true;
      }
      return false;
    },
    [toLogin],
  );

  const refresh = useCallback(async () => {
    try {
      setMe(await client.me());
    } catch (err) {
      handleAuthError(err);
    }
  }, [client, handleAuthError]);

  const signOut = useCallback(async () => {
    try {
      await client.logout();
    } catch {
      // Cookies are cleared server-side when reachable; navigate away regardless.
    }
    toLogin("signed_out");
  }, [client, toLogin]);

  // Re-validate when the tab becomes visible: catches sessions that expired or were
  // revoked elsewhere (e.g. "sign out other sessions" or a password reset).
  useEffect(() => {
    const onVisible = () => {
      if (document.visibilityState === "visible") void refresh();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => document.removeEventListener("visibilitychange", onVisible);
  }, [refresh]);

  const value = useMemo<AuthContextValue>(
    () => ({
      me,
      tenant: me.active_tenant,
      can: (permission) => me.permissions.includes(permission),
      canTenant: (permission) => me.active_tenant?.permissions.includes(permission) ?? false,
      setMe,
      refresh,
      signOut,
      handleAuthError,
    }),
    [me, refresh, signOut, handleAuthError],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}
