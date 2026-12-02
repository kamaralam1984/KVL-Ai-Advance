import { cookies, headers } from "next/headers";

import { type Me, meSchema } from "@/lib/api/contracts";
import { SESSION_COOKIES } from "@/lib/auth/routes";
import { getServerEnv } from "@/lib/config/server-env";

/** Server-side session check result. Server components only. */
export type ServerSession =
  { status: "authenticated"; me: Me } | { status: "anonymous" } | { status: "unavailable" };

/**
 * Validates the session cookie with the API (the source of truth). Called from
 * server components so protected pages are never rendered for anonymous users.
 */
export async function getServerSession(): Promise<ServerSession> {
  const jar = await cookies();
  const cookie = SESSION_COOKIES.map((name) => jar.get(name)).find((c) => c?.value);
  if (!cookie) return { status: "anonymous" };

  const incoming = await headers();
  const forwardedFor = incoming.get("x-forwarded-for");
  try {
    const res = await fetch(`${getServerEnv().API_INTERNAL_URL}/api/v1/auth/me`, {
      headers: {
        accept: "application/json",
        cookie: `${cookie.name}=${cookie.value}`,
        ...(forwardedFor ? { "x-forwarded-for": forwardedFor } : {}),
      },
      cache: "no-store",
      signal: AbortSignal.timeout(5000),
    });
    if (res.status === 401) return { status: "anonymous" };
    if (!res.ok) return { status: "unavailable" };
    const parsed = meSchema.safeParse(await res.json());
    return parsed.success
      ? { status: "authenticated", me: parsed.data }
      : { status: "unavailable" };
  } catch {
    return { status: "unavailable" };
  }
}

/** Path + query of the current request (set by proxy.ts) for post-login return. */
export async function currentPath(): Promise<string> {
  return (await headers()).get("x-kvl-path") ?? "/control-center";
}
