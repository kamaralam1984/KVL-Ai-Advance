import { describe, expect, it, vi } from "vitest";

import { ApiError, createApiClient, readCsrfCookie } from "@/lib/api/client";
import { getServerEnv } from "@/lib/config/server-env";

import { HEALTH, READY } from "./helpers";

function jsonResponse(body: unknown, status = 200, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", ...headers },
  });
}

describe("api client", () => {
  it("calls the versioned endpoint and parses the contract", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse(HEALTH));
    const client = createApiClient({ baseUrl: "http://api.test/", fetchImpl });
    await expect(client.health()).resolves.toEqual(HEALTH);
    expect(fetchImpl.mock.calls[0]?.[0]).toBe("http://api.test/api/v1/health");
  });

  it("accepts a 503 readiness body as data", async () => {
    const notReady = {
      ...READY,
      status: "not_ready",
      checks: [{ name: "database", status: "unavailable" }],
    };
    const client = createApiClient({
      baseUrl: "http://api.test",
      fetchImpl: vi.fn().mockResolvedValue(jsonResponse(notReady, 503)),
    });
    await expect(client.ready()).resolves.toMatchObject({ status: "not_ready" });
  });

  it("maps the standard error schema to ApiError", async () => {
    const body = {
      error: { code: "internal_error", message: "Unexpected", request_id: "req-123456789" },
    };
    const client = createApiClient({
      baseUrl: "http://api.test",
      fetchImpl: vi.fn().mockResolvedValue(jsonResponse(body, 500)),
    });
    const err = await client.health().catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({
      kind: "http",
      status: 500,
      code: "internal_error",
      requestId: "req-123456789",
    });
  });

  it("reports network failures with a safe message", async () => {
    const client = createApiClient({
      baseUrl: "http://api.test",
      fetchImpl: vi.fn().mockRejectedValue(new TypeError("fetch failed: ECONNREFUSED 10.0.0.5")),
    });
    const err = (await client.health().catch((e: unknown) => e)) as ApiError;
    expect(err.kind).toBe("network");
    expect(err.message).not.toContain("10.0.0.5");
  });

  it("rejects responses that break the contract", async () => {
    const client = createApiClient({
      baseUrl: "http://api.test",
      fetchImpl: vi.fn().mockResolvedValue(jsonResponse({ status: "weird" })),
    });
    await expect(client.health()).rejects.toMatchObject({ kind: "contract" });
  });

  it("times out slow requests", async () => {
    const fetchImpl = vi.fn(
      (_url: string, init?: RequestInit) =>
        new Promise<Response>((_, reject) =>
          init?.signal?.addEventListener("abort", () =>
            reject(new DOMException("aborted", "AbortError")),
          ),
        ),
    );
    const client = createApiClient({
      baseUrl: "http://api.test",
      fetchImpl: fetchImpl as unknown as typeof fetch,
    });
    await expect(client.health({ timeoutMs: 20 })).rejects.toMatchObject({ kind: "timeout" });
  });
});

describe("server env validation", () => {
  it("defaults and normalises the internal API URL", () => {
    expect(getServerEnv({}).API_INTERNAL_URL).toBe("http://localhost:8000");
    expect(getServerEnv({ API_INTERNAL_URL: "http://api:8000/" }).API_INTERNAL_URL).toBe(
      "http://api:8000",
    );
  });
  it("rejects invalid URLs", () => {
    expect(() => getServerEnv({ API_INTERNAL_URL: "not a url" })).toThrow(
      /Invalid server configuration/,
    );
  });
});

describe("auth requests", () => {
  it("uses same-origin paths and sends the CSRF token on writes only", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
    const client = createApiClient({ fetchImpl, getCsrfToken: () => "csrf-abc" });
    await client.logout();
    const [url, init] = fetchImpl.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/v1/auth/logout");
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("same-origin");
    expect((init.headers as Record<string, string>)["X-CSRF-Token"]).toBe("csrf-abc");

    fetchImpl.mockResolvedValue(jsonResponse(HEALTH));
    await client.health();
    const getInit = fetchImpl.mock.calls[1]?.[1] as RequestInit;
    expect((getInit.headers as Record<string, string>)["X-CSRF-Token"]).toBeUndefined();
  });

  it("exposes error details such as password problems", async () => {
    const body = {
      error: {
        code: "weak_password",
        message: "Choose a stronger password.",
        request_id: "r1234567",
        details: { problems: ["Use at least 12 characters."] },
      },
    };
    const client = createApiClient({
      fetchImpl: vi.fn().mockResolvedValue(jsonResponse(body, 422)),
    });
    const err = (await client
      .register({ full_name: "A", email: "a@example.com", password: "x" })
      .catch((e: unknown) => e)) as ApiError;
    expect(err.code).toBe("weak_password");
    expect(err.details).toEqual({ problems: ["Use at least 12 characters."] });
  });

  it("reads the CSRF cookie, preferring the __Host- variant", () => {
    expect(readCsrfCookie("a=1; kvl_csrf=plain")).toBe("plain");
    expect(readCsrfCookie("kvl_csrf=plain; __Host-kvl_csrf=hosted")).toBe("hosted");
    expect(readCsrfCookie("other=1")).toBeNull();
  });
});
