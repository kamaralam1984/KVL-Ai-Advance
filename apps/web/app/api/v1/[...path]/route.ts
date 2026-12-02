import type { NextRequest } from "next/server";

import { bodyLimit } from "@/lib/api/body-limit";
import { getServerEnv } from "@/lib/config/server-env";

/**
 * Same-origin backend-for-frontend proxy: the browser only ever talks to the web
 * origin, so session cookies are first-party, HttpOnly and never cross origins
 * (ADR-202). Only an allow-list of headers is forwarded in either direction.
 */
export const dynamic = "force-dynamic";

const REQUEST_HEADERS = [
  "accept",
  "content-type",
  "cookie",
  "origin",
  "sec-fetch-site",
  "user-agent",
  "x-csrf-token",
  "x-forwarded-for",
  "x-request-id",
] as const;

// Hop-by-hop headers, and encoding headers invalidated by fetch's transparent decompression.
const DROP_RESPONSE_HEADERS = new Set([
  "connection",
  "content-encoding",
  "content-length",
  "keep-alive",
  "transfer-encoding",
]);

// Longer than the slowest client timeout (own-voice model upload allows 300 s), so the
// proxy never cuts off a request the browser is still willing to wait for. Each client
// call keeps its own, shorter timeout.
const UPSTREAM_TIMEOUT_MS = 310_000;

function errorResponse(status: number, code: string, message: string): Response {
  return Response.json(
    { error: { code, message, request_id: null } },
    { status, headers: { "cache-control": "no-store" } },
  );
}

async function forward(
  req: NextRequest,
  { params }: { params: Promise<{ path: string[] }> },
): Promise<Response> {
  const { path } = await params;
  if (path.some((segment) => segment === ".." || segment === ".")) {
    return errorResponse(400, "bad_request", "Invalid path.");
  }
  const target = new URL(
    `${getServerEnv().API_INTERNAL_URL}/api/v1/${path.map(encodeURIComponent).join("/")}`,
  );
  target.search = req.nextUrl.search;

  const headers = new Headers();
  for (const name of REQUEST_HEADERS) {
    const value = req.headers.get(name);
    if (value) headers.set(name, value);
  }

  let body: ArrayBuffer | undefined;
  if (req.method !== "GET" && req.method !== "HEAD") {
    body = await req.arrayBuffer();
    if (body.byteLength > bodyLimit(req.headers.get("content-type"), target.pathname)) {
      return errorResponse(413, "payload_too_large", "Request body is too large.");
    }
  }

  let upstream: Response;
  try {
    upstream = await fetch(target, {
      method: req.method,
      headers,
      body,
      redirect: "manual",
      cache: "no-store",
      signal: AbortSignal.timeout(UPSTREAM_TIMEOUT_MS),
    });
  } catch {
    return errorResponse(502, "upstream_unavailable", "The API is unreachable.");
  }

  const out = new Headers();
  upstream.headers.forEach((value, name) => {
    if (name !== "set-cookie" && !DROP_RESPONSE_HEADERS.has(name)) out.set(name, value);
  });
  for (const cookie of upstream.headers.getSetCookie()) out.append("set-cookie", cookie);

  return new Response(upstream.status === 204 ? null : upstream.body, {
    status: upstream.status,
    headers: out,
  });
}

export { forward as DELETE, forward as GET, forward as PATCH, forward as POST, forward as PUT };
