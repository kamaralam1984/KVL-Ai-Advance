import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DialerWorkspace } from "@/features/dialer/dialer-workspace";
import { Keypad } from "@/features/dialer/keypad";
import { elapsedSeconds } from "@/features/dialer/labels";
import { utcToZonedLocal, zonedToUtcIso } from "@/features/dialer/time";
import { api, ApiError } from "@/lib/api/client";
import type { DestinationCheck, DialerCallDetail, DialerConfig } from "@/lib/api/contracts";

import { makeMe, renderWithProviders } from "./helpers";

const AGENT = [
  "tenant.read",
  "dashboard.read",
  "crm.leads.read",
  "crm.leads.contact_details",
  "dialer.view",
  "dialer.use",
  "dialer.search_contacts",
  "dialer.view_recent_calls",
  "dialer.manage_favorites",
  "dialer.add_call_notes",
  "dialer.set_disposition",
  "dialer.create_follow_up",
  "telephony.calls.initiate",
  "telephony.calls.hangup",
];
const me = (perms = AGENT) =>
  makeMe({ active_tenant: { ...makeMe().active_tenant!, permissions: perms } });

const CONFIG: DialerConfig = {
  providers: [
    {
      id: "p1",
      display_name: "Twilio Prod",
      provider_key: "twilio",
      environment: "production",
      status: "connected",
      usable: true,
      reason: null,
      phone_bridge: true,
      softphone: false,
      hangup: true,
      numbers: [
        {
          id: "n1",
          number: "+14155550100",
          label: "Main",
          country: "US",
          usable: true,
          reason: null,
        },
        {
          id: "n2",
          number: "+14155550101",
          label: "SMS",
          country: "US",
          usable: false,
          reason: "No outbound voice on this number.",
        },
      ],
    },
  ],
  channels: {
    phone_bridge: { available: true, reason: null },
    softphone: { available: false, reason: "Enable the browser softphone." },
  },
  default_channel: "phone_bridge",
  default_provider_id: "p1",
  default_number_id: "n1",
  settings: {
    bridge_phone: "+14155550199",
    preferred_channel: null,
    default_provider_id: null,
    default_number_id: null,
  },
  default_region: "IN",
  timezone: "Asia/Kolkata",
};

const valid = (input: string): DestinationCheck => ({
  input,
  valid: true,
  e164: "+919876543210",
  international: "+91 98765 43210",
  national: "098765 43210",
  region: "IN",
  number_type: "mobile",
  reason: null,
  lead: null,
});

function detail(over: Partial<DialerCallDetail["call"]> = {}): DialerCallDetail {
  return {
    call: {
      id: "c1",
      provider_id: "p1",
      provider_call_id: "CA1",
      direction: "outbound",
      from_number: "+14155550100",
      destination: "+919876543210",
      lead_id: null,
      source_type: "manual",
      status: "initiating",
      provider_status: null,
      terminal: false,
      start_requested_at: "2026-11-30T10:00:00Z",
      ring_started_at: null,
      answered_at: null,
      ended_at: null,
      duration_seconds: null,
      error_code: null,
      error_message: null,
      created_at: "2026-11-30T10:00:00Z",
      channel: "phone_bridge",
      agent_leg_status: "ringing",
      initiated_by_user_id: "u1",
      lead_name: null,
      owner_name: "Kamar",
      disposition: null,
      note_count: 0,
      ...over,
    },
    events: [],
    notes: [],
    disposition: null,
    follow_ups: [],
    lead: null,
    provider_name: "Twilio Prod",
    caller_label: "Main",
    can_hangup: true,
    disposition_codes: ["connected", "no_answer", "qualified"],
  };
}

function mockDialer(over: Record<string, unknown> = {}) {
  const fake = {
    config: vi.fn().mockResolvedValue(CONFIG),
    validate: vi.fn().mockImplementation((d: string) => Promise.resolve(valid(d))),
    activeCall: vi.fn().mockResolvedValue(null),
    calls: vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, page_size: 10 }),
    call: vi.fn().mockResolvedValue(detail()),
    contacts: vi.fn().mockResolvedValue([]),
    favorites: vi.fn().mockResolvedValue([]),
    placeCall: vi.fn().mockResolvedValue(detail()),
    hangup: vi.fn().mockResolvedValue(detail({ status: "cancelled", terminal: true })),
    reconcile: vi.fn(),
    addNote: vi.fn(),
    setDisposition: vi.fn(),
    addFollowUp: vi.fn(),
    softphoneToken: vi.fn(),
    ...over,
  };
  vi.spyOn(api, "dialer").mockReturnValue(fake as unknown as ReturnType<typeof api.dialer>);
  return fake;
}

afterEach(() => vi.useRealTimers());

describe("Dialer helpers", () => {
  it("converts follow-up wall times in a zone to UTC and back", () => {
    expect(zonedToUtcIso("2026-12-01T10:30", "Asia/Kolkata")).toBe("2026-12-01T05:00:00.000Z");
    expect(zonedToUtcIso("2026-07-01T09:00", "America/New_York")).toBe("2026-07-01T13:00:00.000Z"); // DST
    expect(zonedToUtcIso("not a date", "UTC")).toBeNull();
    expect(utcToZonedLocal(Date.parse("2026-12-01T05:00:00Z"), "Asia/Kolkata")).toBe(
      "2026-12-01T10:30",
    );
  });

  it("times calls only from the provider's answer and freezes at the final duration", () => {
    const now = Date.parse("2026-11-30T10:01:05Z");
    const base = { answered_at: null, ended_at: null, duration_seconds: null };
    expect(elapsedSeconds(base, now)).toBeNull();
    expect(elapsedSeconds({ ...base, answered_at: "2026-11-30T10:00:00Z" }, now)).toBe(65);
    expect(
      elapsedSeconds(
        { answered_at: "2026-11-30T10:00:00Z", ended_at: null, duration_seconds: 42 },
        now,
      ),
    ).toBe(42);
  });

  it("keypad buttons are accessible and report presses", async () => {
    const onPress = vi.fn();
    const user = userEvent.setup();
    renderWithProviders(<Keypad onPress={onPress} />, "online", { me: me() });
    const pad = screen.getByRole("group", { name: "Dial pad" });
    await user.click(within(pad).getByRole("button", { name: "5" }));
    await user.click(within(pad).getByRole("button", { name: "Star" }));
    await user.click(within(pad).getByRole("button", { name: /Plus/ }));
    expect(onPress.mock.calls.map((c) => c[0])).toEqual(["5", "*", "+"]);
  });
});

describe("Dialer workspace", () => {
  it("is hidden from roles without dialer access", async () => {
    mockDialer();
    renderWithProviders(<DialerWorkspace />, "online", {
      me: me(["tenant.read", "dashboard.read"]),
    });
    expect(await screen.findByText("The dialer isn't available for your role")).toBeInTheDocument();
  });

  it("enters numbers by keypad, keyboard and paste; validates; edits", async () => {
    const d = mockDialer();
    const user = userEvent.setup();
    renderWithProviders(<DialerWorkspace />, "online", { me: me() });
    const input = await screen.findByLabelText("Number to call");
    const pad = screen.getByRole("group", { name: "Dial pad" });
    const call = screen.getByRole("button", { name: "Call" });
    expect(call).toBeDisabled();
    expect(call).toHaveAccessibleDescription("Enter a number.");

    for (const k of ["9", "8", "7"]) await user.click(within(pad).getByRole("button", { name: k }));
    expect(input).toHaveValue("987");
    await user.click(within(pad).getByRole("button", { name: "Star" })); // tones only in calls
    expect(input).toHaveValue("987");
    // Typing while focus is outside any field goes to the dialer.
    (document.activeElement as HTMLElement | null)?.blur();
    await user.keyboard("65");
    expect(input).toHaveValue("98765");
    await user.click(screen.getByRole("button", { name: "Delete last digit" }));
    expect(input).toHaveValue("9876");
    await user.click(screen.getByRole("button", { name: "Clear number" }));
    expect(input).toHaveValue("");
    await user.click(input);
    await user.paste("+91 98765-43210");
    expect(input).toHaveValue("+91 98765-43210");
    await user.type(input, "x"); // letters are refused
    expect(input).toHaveValue("+91 98765-43210");

    expect(await screen.findByText(/\+91 98765 43210 · IN · mobile/)).toBeInTheDocument();
    await waitFor(() => expect(call).toBeEnabled());
    expect(d.validate).toHaveBeenLastCalledWith("+91 98765-43210", null, expect.anything());
    expect(screen.getByText(/rings \+14155550199 first/)).toBeInTheDocument();
  });

  it("explains blocked numbers instead of calling", async () => {
    mockDialer({
      validate: vi.fn().mockResolvedValue({
        ...valid("x"),
        lead: {
          id: "l1",
          name: "Asha Rao",
          company: null,
          phone: "+919876543210",
          phone_masked: false,
          status: "new",
          eligibility: "restricted",
          do_not_contact: true,
          consent_status: "unknown",
        },
      }),
    });
    const user = userEvent.setup();
    renderWithProviders(<DialerWorkspace />, "online", { me: me() });
    await user.type(await screen.findByLabelText("Number to call"), "9876543210");
    const call = screen.getByRole("button", { name: "Call" });
    await waitFor(() =>
      expect(call).toHaveAccessibleDescription(/belongs to Asha Rao: do not contact/),
    );
    expect(call).toBeDisabled();
  });

  it("places an idempotent call, shows truthful live state and hangs up", async () => {
    const d = mockDialer();
    const user = userEvent.setup();
    renderWithProviders(<DialerWorkspace />, "online", { me: me() });
    await user.type(await screen.findByLabelText("Number to call"), "9876543210");
    const call = screen.getByRole("button", { name: "Call" });
    await waitFor(() => expect(call).toBeEnabled());
    await user.click(call);

    expect(d.placeCall).toHaveBeenCalledWith({
      channel: "phone_bridge",
      provider_id: "p1",
      from_number_id: "n1",
      to: "+919876543210",
      idempotency_key: expect.stringMatching(/^web-/),
    });
    const panel = await screen.findByLabelText("Current call");
    // Agent leg ringing ≠ customer connected; no timer before the provider's answer.
    expect(within(panel).getByText("Your phone is ringing")).toBeInTheDocument();
    expect(within(panel).getByText("--:--")).toBeInTheDocument();
    expect(within(panel).getByRole("button", { name: "Mute" })).toHaveAccessibleDescription(
      /Mute on your own phone/,
    );
    expect(within(panel).getByRole("button", { name: "Hold" })).toBeDisabled();

    await user.click(within(panel).getByRole("button", { name: "Hang up" }));
    expect(d.hangup).toHaveBeenCalledWith("c1");
    expect(await screen.findByRole("button", { name: "New call" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Outcome" })).toBeInTheDocument();
  });

  it("recovers the authoritative active call after a page refresh", async () => {
    mockDialer({
      activeCall: vi
        .fn()
        .mockResolvedValue(
          detail({ status: "in_progress", answered_at: new Date(Date.now() - 5000).toISOString() }),
        ),
    });
    renderWithProviders(<DialerWorkspace />, "online", { me: me() });
    const panel = await screen.findByLabelText("Current call");
    expect(within(panel).getAllByText("In progress").length).toBeGreaterThan(0);
    expect(within(panel).getByText(/^0:0\d$/)).toBeInTheDocument();
  });

  it("shows the API's reason when a call is blocked", async () => {
    mockDialer({
      placeCall: vi
        .fn()
        .mockRejectedValue(
          new ApiError(
            "http",
            "This number belongs to a lead without recorded consent. Record consent on the lead first.",
            422,
            "contact_not_eligible",
          ),
        ),
    });
    const user = userEvent.setup();
    renderWithProviders(<DialerWorkspace />, "online", { me: me() });
    await user.type(await screen.findByLabelText("Number to call"), "9876543210");
    const call = screen.getByRole("button", { name: "Call" });
    await waitFor(() => expect(call).toBeEnabled());
    await user.click(call);
    expect(await screen.findByText(/without recorded consent/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Current call")).not.toBeInTheDocument();
  });

  it("never auto-selects an unusable caller number", async () => {
    mockDialer({
      config: vi.fn().mockResolvedValue({
        ...CONFIG,
        default_provider_id: null,
        default_number_id: null,
      }),
    });
    const user = userEvent.setup();
    renderWithProviders(<DialerWorkspace />, "online", { me: me() });
    const from = await screen.findByLabelText("Call from");
    expect(from).toBeDisabled();
    await user.selectOptions(screen.getByLabelText("Provider"), "p1");
    const sms = within(from as HTMLElement).getByRole("option", { name: /SMS — No outbound/ });
    expect(sms).toBeDisabled();
    await act(async () => undefined);
  });
});
