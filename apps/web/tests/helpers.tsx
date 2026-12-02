import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { vi } from "vitest";

import { ShellProvider } from "@/components/shell/shell-context";
import { ToastProvider } from "@/components/ui";
import { AuthProvider } from "@/features/auth/auth-provider";
import {
  UiPreferencesProvider,
  type UiPreferencesClient,
} from "@/features/preferences/ui-preferences-provider";
import { SystemStatusProvider } from "@/features/system-status/system-status-provider";
import type { SystemApi } from "@/lib/api/client";
import type { Me, UiPreferences } from "@/lib/api/contracts";
import { DEFAULT_UI_PREFERENCES } from "@/lib/ui-preferences";
import { ApiError } from "@/lib/api/client";

export const HEALTH = { status: "ok" as const, service: "kvl-ai-call-api", version: "development" };
export const READY = {
  status: "ready" as const,
  service: "kvl-ai-call-api",
  checks: [{ name: "database", status: "ok" as const, latency_ms: 1.4, detail: null }],
  migration_revision: "0001",
};
export const VERSION = {
  service: "kvl-ai-call-api",
  version: "development",
  commit: "abc1234",
  build_time: "unknown",
  api_version: "v1",
  environment: "test",
};

export function fakeClient(mode: "online" | "degraded" | "offline"): SystemApi {
  if (mode === "offline") {
    const fail = vi.fn().mockRejectedValue(new ApiError("network", "The API is unreachable."));
    return { health: fail, ready: fail, version: fail };
  }
  return {
    health: vi.fn().mockResolvedValue(HEALTH),
    ready: vi.fn().mockResolvedValue(
      mode === "online"
        ? READY
        : {
            ...READY,
            status: "not_ready",
            checks: [
              {
                name: "database",
                status: "unavailable",
                latency_ms: null,
                detail: "OperationalError",
              },
            ],
            migration_revision: null,
          },
    ),
    version: vi.fn().mockResolvedValue(VERSION),
  };
}

export function makeMe(overrides: Partial<Me> = {}): Me {
  return {
    user: {
      id: "11111111-1111-1111-1111-111111111111",
      email: "asha@example.com",
      full_name: "Asha Rao",
      email_verified: true,
      created_at: "2026-11-01T10:00:00Z",
    },
    roles: [],
    permissions: [],
    session: {
      id: "22222222-2222-2222-2222-222222222222",
      created_at: "2026-11-29T10:00:00Z",
      expires_at: "2026-12-06T10:00:00Z",
      idle_expires_at: "2026-11-29T22:00:00Z",
    },
    active_tenant: {
      id: "33333333-3333-3333-3333-333333333333",
      name: "Acme Calls",
      slug: "acme-calls",
      status: "active",
      role: "owner",
      role_name: "Owner",
      permissions: [
        "tenant.read",
        "dashboard.read",
        "tenant.settings.read",
        "tenant.settings.manage",
      ],
    },
    mfa: { available: false, enabled: false },
    ...overrides,
  };
}

export function fakeAuthClient(me: Me = makeMe()) {
  return { me: vi.fn().mockResolvedValue(me), logout: vi.fn().mockResolvedValue(undefined) };
}

/** In-memory UI preferences API (starts empty = default layout). */
export function fakePrefsClient(
  initial: UiPreferences = DEFAULT_UI_PREFERENCES,
): UiPreferencesClient & { stored: () => UiPreferences } {
  let stored = initial;
  return {
    stored: () => stored,
    get: vi.fn(async () => ({ preferences: stored, updated_at: null })),
    save: vi.fn(async (p: UiPreferences) => {
      stored = p;
      return { preferences: p, updated_at: new Date().toISOString() };
    }),
    reset: vi.fn(async () => {
      stored = DEFAULT_UI_PREFERENCES;
      return undefined;
    }),
  };
}

export function renderWithProviders(
  ui: ReactElement,
  mode: "online" | "degraded" | "offline" = "online",
  {
    me = makeMe(),
    authClient = fakeAuthClient(me),
    prefsClient = fakePrefsClient(),
  }: {
    me?: Me;
    authClient?: ReturnType<typeof fakeAuthClient>;
    prefsClient?: UiPreferencesClient;
  } = {},
) {
  const client = fakeClient(mode);
  return {
    client,
    authClient,
    prefsClient,
    ...render(
      <AuthProvider initialMe={me} client={authClient}>
        <ToastProvider>
          <SystemStatusProvider client={client} intervalMs={60_000}>
            <UiPreferencesProvider client={prefsClient}>
              <ShellProvider>{ui}</ShellProvider>
            </UiPreferencesProvider>
          </SystemStatusProvider>
        </ToastProvider>
      </AuthProvider>,
    ),
  };
}
