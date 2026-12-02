import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useRouter } from "next/navigation";
import { afterEach, describe, expect, it, vi } from "vitest";

import { LoginForm } from "@/features/auth/login-form";
import { OperationsConsole } from "@/features/operations/operations";
import { PrivacyTab } from "@/features/privacy/privacy-tab";
import { api, ApiError } from "@/lib/api/client";

import { makeMe, renderWithProviders } from "./helpers";

const router = vi.mocked(useRouter)();
afterEach(() => vi.restoreAllMocks());

describe("Two-step sign-in", () => {
  it("asks for the code after the password and only then signs in", async () => {
    vi.spyOn(api, "login").mockRejectedValue(
      new ApiError("http", "Enter the code.", 401, "mfa_required", null, {
        challenge: "c".repeat(40),
      }),
    );
    const verify = vi.spyOn(api.mfa, "verify").mockResolvedValue(makeMe());
    const user = userEvent.setup();
    render(<LoginForm next="/operations" />);
    await user.type(screen.getByLabelText("Email"), "asha@example.com");
    await user.type(screen.getByLabelText("Password"), "violet lantern orbit meadow");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    const codeBox = await screen.findByLabelText("Authentication code");
    expect(router.replace).not.toHaveBeenCalledWith("/operations"); // no session yet
    await user.type(codeBox, "123456");
    await user.click(screen.getByRole("button", { name: "Verify and sign in" }));
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/operations"));
    expect(verify).toHaveBeenCalledWith("c".repeat(40), "123456");
  });
});

const HEALTH = {
  overall: "needs_review",
  checked_at: "2026-12-02T10:00:00Z",
  metrics: { tenants_active: 2, calls_24h: 5 },
  mfa: { platform_users: 2, with_mfa: 1 },
  checks: [
    {
      key: "database",
      label: "Database",
      status: "passed",
      detail: "Responded in 3 ms",
      owner: "Operations owner",
      checked_at: "2026-12-02T10:00:00Z",
    },
    {
      key: "mfa",
      label: "Platform staff MFA",
      status: "failed",
      detail: "1 of 2 platform users",
      owner: "Security owner",
      checked_at: "2026-12-02T10:00:00Z",
    },
    {
      key: "backup",
      label: "Database backup",
      status: "not_tested",
      detail: "No successful backup recorded.",
      owner: "Operations owner",
      checked_at: "2026-12-02T10:00:00Z",
    },
  ],
} as const;

describe("Operations console", () => {
  it("is hidden without the platform permission", () => {
    renderWithProviders(<OperationsConsole />, "online", { me: makeMe() });
    expect(screen.getByText("No access to the operations console")).toBeInTheDocument();
  });

  it("shows measured checks with explicit statuses, never a blanket green", async () => {
    vi.spyOn(api, "ops").mockReturnValue({
      health: vi.fn().mockResolvedValue(HEALTH),
    } as unknown as ReturnType<typeof api.ops>);
    renderWithProviders(<OperationsConsole />, "online", {
      me: makeMe({ permissions: ["operations.read"] }),
    });
    expect(await screen.findByText("1 of 2 platform users")).toBeInTheDocument();
    expect(screen.getByText(/Failed · Security owner/)).toBeInTheDocument();
    expect(screen.getByText(/Not tested · Operations owner/)).toBeInTheDocument();
    expect(screen.getByText(/Passed · Operations owner/)).toBeInTheDocument();
  });
});

describe("Privacy tab", () => {
  it("does not let the requester approve their own request", async () => {
    const me = makeMe({
      active_tenant: { ...makeMe().active_tenant!, permissions: ["privacy.manage"] },
    });
    const req = {
      id: "r1",
      kind: "erasure",
      lead_id: "l1",
      subject: "A. R••• (…0177)",
      verification: "Called back",
      reason: null,
      status: "pending_approval",
      requested_by: me.user.id,
      decided_by: null,
      decided_at: null,
      result: {},
      export_available: false,
      export_expires_at: null,
      created_at: "2026-12-02T10:00:00Z",
    };
    const overview = {
      settings: {
        transcript_retention_days: null,
        intelligence_retention_days: null,
        call_metadata_retention_days: null,
        legal_hold: false,
        legal_hold_reason: null,
        legal_hold_set_at: null,
      },
      recording_retention_days: 90,
      classification: [{ class: "Restricted", examples: "Recordings", rules: "Signed access" }],
      deletion_jobs: [],
    };
    vi.spyOn(api, "privacy").mockReturnValue({
      overview: vi.fn().mockResolvedValue(overview),
      requests: vi.fn().mockResolvedValue([req]),
    } as unknown as ReturnType<typeof api.privacy>);
    renderWithProviders(<PrivacyTab />, "online", { me });
    expect(await screen.findByText("Awaiting another admin")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Place legal hold" })).toBeDisabled(); // key + reason first
  });
});
