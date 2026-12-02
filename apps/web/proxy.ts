import { type NextRequest, NextResponse } from "next/server";

import { devAutoLoginUrl, isPublicPath, SESSION_COOKIES } from "@/lib/auth/routes";

/**
 * Runs before page rendering:
 * 1. Per-request CSP nonce (strict script policy; Next applies the nonce to its scripts).
 * 2. Fast redirect to /login when no session cookie is present. This is a UX
 *    shortcut only — the (app) layout validates the session with the API on the
 *    server, and every API endpoint enforces authentication/authorization itself.
 * 3. HSTS when served over HTTPS (KVL_HTTPS=true).
 */
export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  const hasSessionCookie = SESSION_COOKIES.some((name) => request.cookies.has(name));

  if (!isPublicPath(pathname) && !hasSessionCookie) {
    const devLogin = devAutoLoginUrl(pathname === "/" ? "" : pathname + search);
    if (devLogin) return NextResponse.redirect(new URL(devLogin, request.url));
    const login = request.nextUrl.clone();
    login.pathname = "/login";
    login.search = pathname === "/" ? "" : `?next=${encodeURIComponent(pathname + search)}`;
    return NextResponse.redirect(login);
  }

  const nonce = Buffer.from(crypto.randomUUID()).toString("base64");
  const isDev = process.env.NODE_ENV === "development";
  const https = process.env.KVL_HTTPS === "true";
  // Phase 7: only the dialer may talk to Twilio's voice gateway (browser softphone).
  const softphone = pathname === "/dialer" || pathname.startsWith("/dialer/");
  // Voice Lab loads its same-origin AudioWorklet (/worklets/*). Worklet modules cannot
  // carry a nonce, so this one route trusts same-origin scripts instead of 'strict-dynamic'.
  const voiceLab = pathname === "/voice/lab";
  const csp = [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}'${voiceLab ? "" : " 'strict-dynamic'"}${isDev ? " 'unsafe-eval'" : ""}`,
    // React renders style attributes (layout, motion); a nonce cannot cover attributes.
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' blob: data:",
    "font-src 'self'",
    `connect-src 'self'${isDev ? " ws:" : ""}${softphone ? " https://*.twilio.com wss://*.twilio.com" : ""}`,
    // Voice Studio plays preview audio from blob: URLs (fetched same-origin); the
    // softphone's ring/connect tones are fetched by the Twilio Voice SDK. Set on every
    // route because client-side navigation keeps the first document's policy.
    `media-src 'self' blob:${softphone ? " https://*.twilio.com https://*.twiliocdn.com" : ""}`,
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
    ...(https ? ["upgrade-insecure-requests"] : []),
  ].join("; ");

  const requestHeaders = new Headers(request.headers);
  requestHeaders.set("x-nonce", nonce);
  requestHeaders.set("x-kvl-path", pathname + search);
  requestHeaders.set("Content-Security-Policy", csp);

  const response = NextResponse.next({ request: { headers: requestHeaders } });
  response.headers.set("Content-Security-Policy", csp);
  if (https) {
    response.headers.set("Strict-Transport-Security", "max-age=63072000; includeSubDomains");
  }
  return response;
}

export const config = {
  matcher: [
    {
      source: "/((?!api/|_next/static|_next/image|worklets/|favicon.ico|icon.svg|robots.txt).*)",
      missing: [
        { type: "header", key: "next-router-prefetch" },
        { type: "header", key: "purpose", value: "prefetch" },
      ],
    },
  ],
};
