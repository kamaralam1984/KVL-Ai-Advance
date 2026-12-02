import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useRouter } from "next/navigation";
import { describe, expect, it, vi } from "vitest";

import { CallDetail } from "@/features/telephony/call-detail";
import { CallList } from "@/features/telephony/call-list";
import { NumberList } from "@/features/telephony/number-list";
import { ProviderDetail } from "@/features/telephony/provider-detail";
import { ProviderForm } from "@/features/telephony/provider-form";
import { ProviderList } from "@/features/telephony/provider-list";
import { api, ApiError } from "@/lib/api/client";
import type { Call, PhoneNumber, Provider, ProviderType } from "@/lib/api/contracts";

import { makeMe, renderWithProviders } from "./helpers";

const ADMIN = [
  "tenant.read",
  "dashboard.read",
  "telephony.providers.view",
  "telephony.providers.manage",
  "telephony.providers.test",
  "telephony.providers.activate",
  "telephony.providers.disable",
  "telephony.numbers.view",
  "telephony.numbers.manage",
  "telephony.calls.view",
  "telephony.calls.initiate",
  "telephony.calls.hangup",
  "telephony.diagnostics.view",
  "telephony.webhooks.replay",
];
const MANAGER = [
  "tenant.read",
  "dashboard.read",
  "telephony.providers.view",
  "telephony.numbers.view",
  "telephony.calls.view",
  "telephony.diagnostics.view",
];
const me = (perms = ADMIN) =>
  makeMe({ active_tenant: { ...makeMe().active_tenant!, permissions: perms } });

const TYPE: ProviderType = {
  key: "twilio",
  name: "Twilio",
  description: "Twilio Programmable Voice.",
  docs_url: "https://www.twilio.com/docs/voice/api",
  fields: [
    {
      key: "account_sid",
      label: "Account SID",
      secret: false,
      help: "Starts with AC.",
      pattern: "^AC[0-9a-fA-F]{32}$",
    },
    {
      key: "auth_token",
      label: "Auth Token",
      secret: true,
      help: "32 hex.",
      pattern: "^[0-9a-fA-F]{32}$",
    },
  ],
};
const PROVIDER: Provider = {
  id: "p1",
  provider_key: "twilio",
  provider_name: "Twilio",
  display_name: "Twilio Prod",
  environment: "production",
  status: "configured",
  enabled: false,
  capabilities: {},
  config_public: { account_sid: "AC123" },
  credential_hint: "••••ffff",
  last_test_at: null,
  last_test_result: null,
  last_test_message: null,
  last_event_at: null,
  webhook_url: "https://api.example.com/api/v1/webhooks/telephony/twilio/p1",
  created_at: "2026-11-30T00:00:00Z",
  updated_at: "2026-11-30T00:00:00Z",
};
const NUMBER: PhoneNumber = {
  id: "n1",
  provider_id: "p1",
  provider_resource_id: "PN1",
  number: "+14155550100",
  masked: false,
  display_label: "Main",
  country: "US",
  capabilities: { voice: true, outbound: true, inbound: true },
  purpose: null,
  enabled: true,
  status: "active",
  last_verified_at: null,
};
const CALL: Call = {
  id: "c1",
  provider_id: "p1",
  provider_call_id: "CA1",
  direction: "outbound",
  from_number: "+14155550100",
  destination: "+14155550123",
  lead_id: null,
  source_type: "test",
  status: "ringing",
  provider_status: "ringing",
  terminal: false,
  start_requested_at: "2026-11-30T00:00:00Z",
  ring_started_at: null,
  answered_at: null,
  ended_at: null,
  duration_seconds: null,
  error_code: null,
  error_message: null,
  created_at: "2026-11-30T00:00:00Z",
  channel: "provider_message",
  agent_leg_status: null,
  initiated_by_user_id: null,
};
const DIAG = {
  provider_id: "p1",
  status: "configured",
  enabled: false,
  webhook_url: PROVIDER.webhook_url,
  last_event_at: null,
  checks: [{ key: "connection", label: "Last connection test", ok: false, detail: "Never tested" }],
  webhook_counts: {},
  avg_event_latency_s: null,
  calls_24h: {},
  connected_rate_24h: null,
};

function mockTel<T extends Record<string, unknown>>(over: T = {} as T) {
  const fake = {
    providerTypes: vi.fn().mockResolvedValue([TYPE]),
    providers: vi.fn().mockResolvedValue([PROVIDER]),
    provider: vi.fn().mockResolvedValue(PROVIDER),
    createProvider: vi.fn().mockResolvedValue(PROVIDER),
    testProvider: vi.fn(),
    activate: vi.fn(),
    disable: vi.fn(),
    diagnostics: vi.fn().mockResolvedValue(DIAG),
    events: vi.fn().mockResolvedValue([]),
    audit: vi.fn().mockResolvedValue([]),
    numbers: vi.fn().mockResolvedValue([NUMBER]),
    updateNumber: vi.fn(),
    calls: vi.fn().mockResolvedValue({ items: [CALL], total: 1, page: 1, page_size: 25 }),
    call: vi.fn().mockResolvedValue({ call: CALL, events: [] }),
    placeCall: vi.fn(),
    hangup: vi.fn(),
    reconcile: vi.fn(),
    ...over,
  };
  vi.spyOn(api, "telephony").mockReturnValue(fake as unknown as ReturnType<typeof api.telephony>);
  return fake;
}

describe("Telephony providers", () => {
  it("shows a truthful empty state and hides add for managers", async () => {
    mockTel({ providers: vi.fn().mockResolvedValue([]) });
    renderWithProviders(<ProviderList />, "online", { me: me(MANAGER) });
    expect(await screen.findByText("No telephony provider connected")).toBeInTheDocument();
    const add = screen.getByRole("button", { name: /Add provider/ });
    expect(add).toBeDisabled();
    expect(add).toHaveAccessibleDescription(/owners and admins/);
  });

  it("lists providers with status and masked credential hint only", async () => {
    mockTel();
    renderWithProviders(<ProviderList />, "online", { me: me() });
    expect(await screen.findByRole("link", { name: "Twilio Prod" })).toHaveAttribute(
      "href",
      "/telephony/providers/p1",
    );
    expect(screen.getByText("Not tested")).toBeInTheDocument();
    expect(screen.getByText(/••••ffff/)).toBeInTheDocument();
  });

  it("walks the setup wizard, validates and masks credentials, and maps server errors", async () => {
    const SID = `AC${"0".repeat(32)}`;
    const tel = mockTel({
      createProvider: vi
        .fn()
        .mockRejectedValueOnce(
          new ApiError(
            "http",
            "Account SID is not in the expected format.",
            400,
            "invalid_config",
            null,
            {
              field: "account_sid",
            },
          ),
        )
        .mockResolvedValueOnce(PROVIDER),
    });
    const user = userEvent.setup();
    renderWithProviders(<ProviderForm />, "online", { me: me() });
    const steps = await screen.findByRole("list", { name: "Provider setup steps" });
    expect(within(steps).getAllByRole("listitem")).toHaveLength(7);
    expect(within(steps).getByText("Provider").closest("li")).toHaveAttribute(
      "aria-current",
      "step",
    );
    await user.click(screen.getByRole("button", { name: "Continue" })); // 1 → environment
    await user.selectOptions(screen.getByLabelText("Environment"), "sandbox");
    await user.click(screen.getByRole("button", { name: "Continue" })); // 2 → credentials

    const token = screen.getByLabelText("Auth Token");
    expect(token).toHaveAttribute("type", "password");
    await user.type(screen.getByLabelText("Account SID"), "nope");
    await user.type(token, "f".repeat(32));
    await user.click(screen.getByRole("button", { name: "Continue" }));
    // Client-side format check: stays on the step, nothing is sent.
    expect(screen.getByLabelText("Account SID")).toHaveAttribute("aria-invalid", "true");
    expect(tel.createProvider).not.toHaveBeenCalled();
    await user.clear(screen.getByLabelText("Account SID"));
    await user.type(screen.getByLabelText("Account SID"), SID);
    await user.click(screen.getByRole("button", { name: "Continue" })); // 3 → review

    expect(screen.getByText("•••• (hidden)")).toBeInTheDocument();
    expect(document.body).not.toHaveTextContent("f".repeat(32)); // secret never echoed
    await user.click(screen.getByRole("button", { name: "Save provider" }));
    // Server rejects a field: back to credentials with the field marked.
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Account SID is not in the expected format.",
    );
    expect(screen.getByLabelText("Account SID")).toHaveAttribute("aria-invalid", "true");
    await user.click(screen.getByRole("button", { name: "Continue" }));
    await user.click(screen.getByRole("button", { name: "Save provider" }));
    await waitFor(() => expect(tel.createProvider).toHaveBeenCalledTimes(2));
    expect(tel.createProvider.mock.calls[1]?.[0]).toMatchObject({
      provider_key: "twilio",
      environment: "sandbox",
      config: { account_sid: SID, auth_token: "f".repeat(32) },
    });
    expect(useRouter().push).toHaveBeenCalledWith("/telephony/providers/p1?created=1");
  });

  it("requires a passing test before activation and reports a failed test truthfully", async () => {
    const failed = {
      ...PROVIDER,
      status: "error",
      last_test_at: new Date().toISOString(),
      last_test_result: "auth_failed",
      last_test_message: "Twilio rejected the Account SID or Auth Token.",
    };
    const tel = mockTel({ testProvider: vi.fn().mockResolvedValue(failed) });
    const user = userEvent.setup();
    renderWithProviders(<ProviderDetail providerId="p1" />, "online", { me: me() });
    const activate = await screen.findByRole("button", { name: "Activate for calling" });
    expect(activate).toBeDisabled();
    expect(activate).toHaveAccessibleDescription(/successful connection test/);
    await user.click(screen.getByRole("button", { name: "Test connection" }));
    expect(await screen.findByText("Connection failed")).toBeInTheDocument();
    expect(screen.getByText(/Twilio rejected the Account SID/)).toBeInTheDocument();
    expect(tel.testProvider).toHaveBeenCalledWith("p1");
    expect(screen.getByRole("button", { name: "Activate for calling" })).toBeDisabled();
  });

  it("enables activation right after a passing test", async () => {
    const ok = {
      ...PROVIDER,
      status: "connected",
      last_test_at: new Date().toISOString(),
      last_test_result: "passed",
      last_test_message: "Connected to Acme (Full).",
    };
    mockTel({
      provider: vi.fn().mockResolvedValue({
        ...ok,
        capabilities: {
          outbound_calls: true,
          hangup: true,
          inbound_calls: false,
          account_type: "Full",
        },
      }),
      audit: vi.fn().mockResolvedValue([
        {
          id: "a1",
          created_at: new Date().toISOString(),
          event_type: "telephony.provider.tested",
          actor_name: "Owner One",
          details: { result: "passed" },
        },
      ]),
    });
    renderWithProviders(<ProviderDetail providerId="p1" />, "online", { me: me() });
    expect(await screen.findByRole("button", { name: "Activate for calling" })).toBeEnabled();
    expect(screen.getByRole("button", { name: /Sync numbers/ })).toBeEnabled();
    const steps = screen.getByRole("list", { name: "Provider setup steps" });
    expect(within(steps).getByText("Capabilities").closest("li")).toHaveAttribute(
      "aria-current",
      "step",
    );
    const caps = screen.getByRole("list", { name: "Provider capabilities" });
    expect(within(caps).getByText(/Outbound calls/)).toHaveTextContent("supported");
    expect(within(caps).getByText(/Inbound calls/)).toHaveTextContent("not supported");
    expect(screen.getByText("Reported by provider")).toBeInTheDocument();
    const audit = await screen.findByRole("list", { name: "Provider audit history" });
    expect(within(audit).getByText("Connection tested")).toBeInTheDocument();
    expect(within(audit).getByText("Owner One")).toBeInTheDocument();
  });

  it("shows capabilities as unverified and setup at the test step before a passing test", async () => {
    mockTel();
    renderWithProviders(<ProviderDetail providerId="p1" />, "online", { me: me() });
    const steps = await screen.findByRole("list", { name: "Provider setup steps" });
    expect(within(steps).getByText("Connection test").closest("li")).toHaveAttribute(
      "aria-current",
      "step",
    );
    expect(screen.getByText("Not verified")).toBeInTheDocument();
    expect(
      screen.getByText(/discovered from the provider during a successful connection test/),
    ).toBeInTheDocument();
    expect(await screen.findByText("No recorded changes yet.")).toBeInTheDocument();
  });
});

describe("Numbers and calls", () => {
  it("lets managers view but not change numbers", async () => {
    mockTel();
    renderWithProviders(<NumberList />, "online", { me: me(MANAGER) });
    const toggle = await screen.findByRole("switch", { name: /Use \+14155550100 for calls/ });
    expect(toggle).toBeDisabled();
  });

  it("blocks the test call form when no provider is active and explains why", async () => {
    mockTel();
    const user = userEvent.setup();
    renderWithProviders(<CallList />, "online", { me: me() });
    await user.click(await screen.findByRole("button", { name: "Place test call" }));
    const dialog = await screen.findByRole("dialog", { name: "Place a test call" });
    expect(await within(dialog).findByRole("status")).toHaveTextContent(/No active provider/);
    expect(within(dialog).getByRole("button", { name: "Call now" })).toBeDisabled();
  });

  it("reuses the idempotency key when retrying the same call after an error", async () => {
    const tel = mockTel({
      providers: vi.fn().mockResolvedValue([{ ...PROVIDER, status: "connected", enabled: true }]),
      placeCall: vi
        .fn()
        .mockRejectedValueOnce(new ApiError("timeout", "The API did not respond in time."))
        .mockResolvedValueOnce(CALL),
    });
    const user = userEvent.setup();
    renderWithProviders(<CallList />, "online", { me: me() });
    await user.click(await screen.findByRole("button", { name: "Place test call" }));
    const dialog = await screen.findByRole("dialog", { name: "Place a test call" });
    await user.type(await within(dialog).findByLabelText("Phone number to call"), "+14155550123");
    await user.click(within(dialog).getByRole("button", { name: "Call now" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(/Retrying is safe/);
    await user.click(within(dialog).getByRole("button", { name: "Call now" }));
    await waitFor(() => expect(tel.placeCall).toHaveBeenCalledTimes(2));
    const [first, second] = tel.placeCall.mock.calls.map(
      (c) => c[0] as { idempotency_key: string },
    );
    expect(first!.idempotency_key).toBe(second!.idempotency_key);
    expect(first).toMatchObject({ provider_id: "p1", from_number_id: "n1", to: "+14155550123" });
    expect(useRouter().push).toHaveBeenCalledWith("/telephony/calls/c1");
  });

  it("explains an unknown (ambiguous) call and never shows it as connected", async () => {
    mockTel({
      call: vi.fn().mockResolvedValue({
        call: {
          ...CALL,
          status: "unknown",
          provider_call_id: null,
          provider_status: "request_ambiguous",
        },
        events: [
          {
            id: "e1",
            event_type: "call.status_unknown",
            status: "unknown",
            provider_status: "request_ambiguous",
            applied: true,
            event_timestamp: null,
            received_at: "2026-11-30T00:00:01Z",
          },
        ],
      }),
    });
    renderWithProviders(<CallDetail callId="c1" />, "online", { me: me() });
    expect(await screen.findByRole("status")).toHaveTextContent(/was not retried automatically/);
    const hangup = screen.getByRole("button", { name: "Hang up" });
    expect(hangup).toBeDisabled();
    expect(hangup).toHaveAccessibleDescription(/not confirmed this call/);
    expect(screen.getByRole("button", { name: "Check status with provider" })).toBeEnabled();
  });

  it("marks late events as recorded but not applied", async () => {
    mockTel({
      call: vi.fn().mockResolvedValue({
        call: { ...CALL, status: "completed", terminal: true, duration_seconds: 42 },
        events: [
          {
            id: "e1",
            event_type: "call.completed",
            status: "completed",
            provider_status: "completed",
            applied: true,
            event_timestamp: null,
            received_at: "2026-11-30T00:00:02Z",
          },
          {
            id: "e2",
            event_type: "call.ringing",
            status: "ringing",
            provider_status: "ringing",
            applied: false,
            event_timestamp: null,
            received_at: "2026-11-30T00:00:03Z",
          },
        ],
      }),
    });
    renderWithProviders(<CallDetail callId="c1" />, "online", { me: me() });
    expect(await screen.findByText("Late — recorded, not applied")).toBeInTheDocument();
    expect(screen.getByText("0:42")).toBeInTheDocument();
    expect(screen.queryByText(/refreshing every/)).not.toBeInTheDocument();
  });
});

describe("Telephony polling (ADR-603)", () => {
  it("refreshes while visible, pauses when hidden, and refreshes on return", async () => {
    const { renderHook } = await import("@testing-library/react");
    const { useVisiblePoll } = await import("@/features/telephony/use-visible-poll");
    vi.useFakeTimers();
    const refresh = vi.fn();
    let state: DocumentVisibilityState = "visible";
    const spy = vi.spyOn(document, "visibilityState", "get").mockImplementation(() => state);
    try {
      const { unmount } = renderHook(() => useVisiblePoll(refresh, 1_000));
      vi.advanceTimersByTime(2_500);
      expect(refresh).toHaveBeenCalledTimes(2);
      state = "hidden";
      document.dispatchEvent(new Event("visibilitychange"));
      vi.advanceTimersByTime(5_000);
      expect(refresh).toHaveBeenCalledTimes(2); // paused
      state = "visible";
      document.dispatchEvent(new Event("visibilitychange"));
      expect(refresh).toHaveBeenCalledTimes(3); // immediate catch-up
      unmount();
      vi.advanceTimersByTime(5_000);
      expect(refresh).toHaveBeenCalledTimes(3);
    } finally {
      spy.mockRestore();
      vi.useRealTimers();
    }
  });
});
