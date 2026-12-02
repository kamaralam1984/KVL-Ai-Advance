/** Sign-in related pages: never valid as a post-login return target. */
export const AUTH_PAGES = [
  "/login",
  "/register",
  "/verify-email",
  "/forgot-password",
  "/reset-password",
] as const;

/** Public (unauthenticated) pages. Everything else in the app requires a session. */
export const PUBLIC_PATHS = [...AUTH_PAGES, "/invitations"] as const;

export const SESSION_COOKIES = ["__Host-kvl_session", "kvl_session"] as const;
export const DEFAULT_AFTER_LOGIN = "/control-center";

export function isPublicPath(pathname: string): boolean {
  return PUBLIC_PATHS.some((p) => pathname === p || pathname.startsWith(`${p}/`));
}

/**
 * Validates a post-login redirect target. Only same-site relative paths are
 * allowed — never protocol-relative (`//evil`) or backslash tricks — to prevent
 * open redirects.
 */
export function safeNextPath(raw: string | null | undefined): string {
  if (!raw || !raw.startsWith("/") || raw.startsWith("//") || raw.includes("\\")) {
    return DEFAULT_AFTER_LOGIN;
  }
  const path = raw.split("?")[0] ?? "";
  if (
    /[\u0000-\u001f]/.test(raw) ||
    AUTH_PAGES.some((p) => path === p || path.startsWith(`${p}/`))
  ) {
    return DEFAULT_AFTER_LOGIN;
  }
  return raw;
}

/**
 * Development-only: when KVL_DEV_AUTO_LOGIN=true, signed-out visitors are sent to the
 * API's dev-login endpoint instead of /login. The API refuses it outside development.
 */
export function devAutoLoginUrl(
  next: string,
  env: Record<string, string | undefined> = process.env,
): string | null {
  if (env.KVL_DEV_AUTO_LOGIN !== "true") return null;
  return `/api/v1/auth/dev-login?next=${encodeURIComponent(safeNextPath(next))}`;
}
