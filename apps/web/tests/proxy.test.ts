// @vitest-environment node
import { NextRequest } from "next/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { proxy } from "@/proxy";

function req(path: string, cookie?: string) {
  return new NextRequest(`http://localhost:3000${path}`, {
    headers: cookie ? { cookie } : {},
  });
}

describe("proxy", () => {
  afterEach(() => vi.unstubAllEnvs());

  it("sends anonymous visitors to dev-login when KVL_DEV_AUTO_LOGIN=true", () => {
    vi.stubEnv("KVL_DEV_AUTO_LOGIN", "true");
    const res = proxy(req("/telephony/providers?x=1"));
    const location = new URL(res.headers.get("location") ?? "");
    expect(location.pathname).toBe("/api/v1/auth/dev-login");
    expect(location.searchParams.get("next")).toBe("/telephony/providers?x=1");
    expect(proxy(req("/login")).headers.get("location")).toBeNull();
  });

  it("redirects anonymous visitors of protected pages to sign-in with a return path", () => {
    const res = proxy(req("/account/security?tab=sessions"));
    expect(res.status).toBe(307);
    const location = new URL(res.headers.get("location") ?? "");
    expect(location.pathname).toBe("/login");
    expect(location.searchParams.get("next")).toBe("/account/security?tab=sessions");
  });

  it("lets public pages through and sets a nonce-based CSP", () => {
    const res = proxy(req("/login"));
    expect(res.headers.get("location")).toBeNull();
    const csp = res.headers.get("content-security-policy") ?? "";
    expect(csp).toMatch(/script-src 'self' 'nonce-[A-Za-z0-9+/=]+' 'strict-dynamic'/);
    expect(csp).toContain("frame-ancestors 'none'");
    expect(csp).toContain("object-src 'none'");
  });

  it("uses a fresh nonce per request", () => {
    const a = proxy(req("/login")).headers.get("content-security-policy");
    const b = proxy(req("/login")).headers.get("content-security-policy");
    expect(a).not.toEqual(b);
  });

  it("allows protected pages when a session cookie is present (validated server-side)", () => {
    const res = proxy(req("/control-center", "kvl_session=abc"));
    expect(res.headers.get("location")).toBeNull();
    expect(res.headers.get("content-security-policy")).toBeTruthy();
  });
});

describe("API proxy body limits", () => {
  it("keeps JSON small but lets file uploads through (the API enforces per-feature limits)", async () => {
    const { bodyLimit, MAX_JSON_BODY_BYTES, MAX_UPLOAD_BODY_BYTES } =
      await import("@/lib/api/body-limit");
    expect(bodyLimit("application/json")).toBe(MAX_JSON_BODY_BYTES);
    expect(bodyLimit(null)).toBe(MAX_JSON_BODY_BYTES);
    expect(bodyLimit("multipart/form-data; boundary=x")).toBe(MAX_UPLOAD_BODY_BYTES);
    expect(MAX_UPLOAD_BODY_BYTES).toBeGreaterThanOrEqual(15 * 1024 * 1024 + 64 * 1024); // KB documents fit
    const model =
      "/api/v1/tenants/t/voice-studio/my-voice/0b7a2c1e-1111-4a2b-9c3d-2e4f5a6b7c8d/model";
    expect(bodyLimit("multipart/form-data; boundary=x", model)).toBeGreaterThanOrEqual(
      200 * 1024 * 1024,
    );
    expect(bodyLimit("application/json", model)).toBe(MAX_JSON_BODY_BYTES);
    expect(bodyLimit("multipart/form-data; boundary=x", model + "/x")).toBe(MAX_UPLOAD_BODY_BYTES);
  });
});
