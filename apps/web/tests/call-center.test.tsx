import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AgentWorkspace } from "@/features/call-center/agent-workspace";
import { SupervisorDashboard } from "@/features/call-center/supervisor";
import { api } from "@/lib/api/client";
import type { CcSupervisor, CcWorkspace } from "@/lib/api/contracts";

import { makeMe, renderWithProviders } from "./helpers";

const PERMS = [
  "tenant.read",
  "callcenter.workspace.view",
  "callcenter.presence.manage",
  "callcenter.call.inbound.handle",
  "callcenter.call.transfer",
  "callcenter.call.hold",
  "callcenter.team.view",
];
const me = () => makeMe({ active_tenant: { ...makeMe().active_tenant!, permissions: PERMS } });

const CAPS = {
  accept: { supported: true, reason: null },
  hangup: { supported: true, reason: null },
  mute: { supported: true, reason: null },
  hold: { supported: true, reason: null },
  consult: { supported: true, reason: null },
  transfer_blind: { supported: true, reason: null },
  monitor: { supported: false, reason: "Monitoring is off for this workspace." },
  whisper: { supported: false, reason: "Monitoring is off for this workspace." },
  recording: { supported: false, reason: "Recording is off by policy." },
};

const WS: CcWorkspace = {
  presence: {
    status: "available",
    stored_status: "available",
    reason: null,
    version: 3,
    since: new Date(Date.now() - 65_000).toISOString(),
    wrap_up_until: null,
    current_call_id: null,
  },
  offers: [
    {
      entry_id: "e1",
      queue: "Sales",
      wait_s: 12,
      expires_at: new Date(Date.now() + 15_000).toISOString(),
      caller: {
        number: "+14155550123",
        lead: { id: "l1", name: "Ravi Kumar", company: null, do_not_contact: false },
      },
      transfers: 0,
    },
  ],
  current: null,
  queues: [],
  member_of_team: true,
  channel: { kind: "phone", phone: "+14155550199" },
  settings: { wrap_up_s: 60, offer_timeout_s: 20, recording_policy: "off" },
  capabilities: CAPS,
  cursor: 5,
};

function mock(ws: CcWorkspace) {
  const fake = {
    workspace: vi.fn().mockResolvedValue(ws),
    heartbeat: vi.fn().mockResolvedValue(ws.presence),
    events: vi.fn().mockResolvedValue({ cursor: 5, events: [] }),
    setPresence: vi
      .fn()
      .mockResolvedValue({ ...ws.presence, status: "break", stored_status: "break" }),
    accept: vi.fn().mockResolvedValue({ entry_id: "e1", call_id: "c1", status: "assigned" }),
    decline: vi.fn().mockResolvedValue(undefined),
    softphoneToken: vi.fn(),
    dispositions: vi.fn().mockResolvedValue({ items: [] }),
    teams: vi.fn().mockResolvedValue({ items: [] }),
    supervisor: vi.fn(),
    pauseQueue: vi.fn(),
    override: vi.fn(),
  };
  vi.spyOn(api, "callCenter").mockReturnValue(fake as unknown as ReturnType<typeof api.callCenter>);
  vi.spyOn(api, "dialer").mockReturnValue({
    config: vi.fn().mockResolvedValue({ providers: [], default_channel: null }),
  } as unknown as ReturnType<typeof api.dialer>);
  return fake;
}

afterEach(() => vi.restoreAllMocks());

describe("Call center agent workspace", () => {
  it("shows real presence, the offer with its caller, and accepts it", async () => {
    const fake = mock(WS);
    const user = userEvent.setup();
    renderWithProviders(<AgentWorkspace />, "online", { me: me() });
    const consoleDev = await screen.findByRole("region", { name: "Agent console" });
    expect(within(consoleDev).getByRole("button", { name: "Available" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getByText(/Calls ring your phone \+14155550199/)).toBeInTheDocument();
    const offers = screen.getByRole("region", { name: "Incoming offers" });
    expect(within(offers).getByText(/Sales: Ravi Kumar/)).toBeInTheDocument();
    await user.click(within(offers).getByRole("button", { name: "Accept" }));
    expect(fake.accept).toHaveBeenCalledWith("e1");
    await user.click(within(consoleDev).getByRole("button", { name: "On break" }));
    expect(fake.setPresence).toHaveBeenCalledWith(
      expect.objectContaining({ status: "break", version: 3 }),
    );
    expect(fake.heartbeat).toHaveBeenCalled();
  });

  it("in-call controls act on the provider room; monitoring is always visible to the agent", async () => {
    const fake = mock({
      ...WS,
      offers: [],
      presence: {
        ...WS.presence,
        status: "on_call",
        stored_status: "on_call",
        current_call_id: "c1",
      },
      current: {
        call_id: "c1",
        direction: "inbound",
        channel: "inbound",
        status: "in_progress",
        answered_at: new Date(Date.now() - 30_000).toISOString(),
        ended_at: null,
        duration_seconds: null,
        queue: "Sales",
        script: "Greet the caller by name.",
        caller: { number: "+14155550123", lead: null },
        wrapped_up: false,
        capabilities: CAPS,
        room: {
          status: "active",
          customer_held: false,
          recording: true,
          consulting: false,
          my_muted: false,
          my_line: "joined",
          participants: [
            {
              role: "customer",
              name: "+1415…0123",
              status: "joined",
              muted: false,
              held: false,
              monitor_mode: null,
              is_me: false,
            },
            {
              role: "agent",
              name: "You",
              status: "joined",
              muted: false,
              held: false,
              monitor_mode: null,
              is_me: true,
            },
            {
              role: "supervisor",
              name: "Asha",
              status: "joined",
              muted: false,
              held: false,
              monitor_mode: "whisper",
              is_me: false,
            },
          ],
        },
      },
    });
    const hold = vi.fn().mockResolvedValue({ held: true });
    const muteFn = vi.fn().mockResolvedValue({ muted: true });
    Object.assign(fake, { hold, mute: muteFn });
    const user = userEvent.setup();
    renderWithProviders(<AgentWorkspace />, "online", { me: me() });
    const live = await screen.findByRole("region", { name: "Live call" });
    expect(within(live).getByText("Greet the caller by name.")).toBeInTheDocument();
    expect(within(live).getByRole("status")).toHaveTextContent("Asha is whispering to the agent");
    expect(within(live).getByText("Recording")).toBeInTheDocument();
    await user.click(within(live).getByRole("button", { name: "Hold" }));
    expect(hold).toHaveBeenCalledWith("c1", true);
    await user.click(within(live).getByRole("button", { name: "Mute" }));
    expect(muteFn).toHaveBeenCalledWith("c1", true); // server-side mute: works on a phone too
    expect(within(live).getByRole("button", { name: "Consult" })).toBeEnabled();
    expect(within(live).getByText(/Not available on this call \(3\)/)).toBeInTheDocument();
    expect(within(live).getAllByText(/Monitoring is off/, { selector: "li" })).toHaveLength(2);
    // Status buttons are locked during a call.
    expect(screen.getByRole("button", { name: "On break" })).toBeDisabled();
  });
});

describe("Supervisor dashboard", () => {
  it("shows counts from the server and needs team.manage to change someone's status", async () => {
    const fake = mock(WS);
    const sup: CcSupervisor = {
      agents: [
        {
          user_id: "u1",
          name: "Asha",
          teams: ["Sales desk"],
          skills: ["hindi"],
          status: "available",
          reason: null,
          status_for_s: 40,
          current_call_id: null,
        },
        {
          user_id: "u2",
          name: "Vikram",
          teams: ["Sales desk"],
          skills: [],
          status: "on_call",
          reason: null,
          status_for_s: 90,
          current_call_id: "c9",
        },
      ],
      waiting: [
        { entry_id: "e2", queue: "Sales", status: "waiting", wait_s: 200, offered_to: null },
      ],
      active_calls: [
        { call_id: "c9", agent: "Vikram", direction: "inbound", status: "in_progress", talk_s: 80 },
      ],
      today: { offered_calls: 4, by_status: { assigned: 3, waiting: 1 } },
      providers: [],
      alerts: [{ level: "warning", message: "A caller has waited 3 min in Sales." }],
      queues: [],
      generated_at: new Date().toISOString(),
      cursor: 9,
    };
    fake.supervisor.mockResolvedValue(sup);
    renderWithProviders(<SupervisorDashboard />, "online", { me: me() });
    const floor = await screen.findByRole("region", { name: "Floor status" });
    expect(within(floor).getByText("Waiting")).toBeInTheDocument();
    expect(screen.getByText("A caller has waited 3 min in Sales.")).toBeInTheDocument();
    const buttons = screen.getAllByRole("button", { name: "Change status" });
    expect(buttons.every((b) => (b as HTMLButtonElement).disabled)).toBe(true); // no team.manage
  });
});
