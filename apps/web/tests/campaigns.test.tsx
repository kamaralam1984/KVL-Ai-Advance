import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { CampaignWorkspace } from "@/features/campaigns/campaign-workspace";
import { CampaignsHome } from "@/features/campaigns/campaigns-home";
import { api, ApiError } from "@/lib/api/client";
import type { CampaignDetail } from "@/lib/api/contracts";

import { makeMe, renderWithProviders } from "./helpers";

const ALL = [
  "tenant.read",
  "campaigns.view",
  "campaigns.manage",
  "campaigns.operate",
  "campaigns.export",
  "agents.view",
];
const me = (perms = ALL) =>
  makeMe({ active_tenant: { ...makeMe().active_tenant!, permissions: perms } });
const EXEC = {
  available: true,
  phase: 14,
  reason: "Approved campaigns are executed from the execution console (Phase 14 auto dialer).",
};

const CONFIG = {
  schema_version: 1,
  goals: {
    primary: "Book demos",
    secondary: [],
    success_definition: "",
    required_fields: [],
    outcomes: [],
    completion: "",
    notes: "",
  },
  agent: { agent_id: null, version_id: null },
  audience: {
    type: "crm_filter",
    filters: {
      status: [],
      tag_ids: [],
      source: [],
      language: null,
      assigned: null,
      priority: null,
    },
    lead_ids: [],
    exclude_tag_ids: [],
  },
  schedule: {
    start_date: null,
    end_date: null,
    timezone: "Asia/Kolkata",
    tz_strategy: "contact_local",
    days: ["mon"],
    windows: [{ start: "10:00", end: "19:00" }],
    blackout_dates: [],
  },
  attempt_policy: {
    version: 1,
    max_attempts: 3,
    attempts_per_day: 1,
    min_interval_hours: 24,
    retryable: ["no_answer"],
    non_retryable: ["not_interested"],
    priority_strategy: "crm_priority",
    campaign_priority: "normal",
    daily_cap: null,
  },
  rules: {
    qualification: [],
    disqualification: [],
    handoff: "",
    escalation: "",
    follow_up: "",
    restricted_actions: [],
  },
};
const DETAIL: CampaignDetail = {
  id: "c1",
  name: "Demo calls",
  description: null,
  campaign_type: "human_assisted",
  objective: "Book demos",
  tags: [],
  status: "approved",
  revision: 4,
  owner_id: null,
  agent_id: null,
  agent_version_id: null,
  agent_name: null,
  agent_version: null,
  audience_total: 7,
  audience_eligible: 2,
  timezone: "Asia/Kolkata",
  start_date: null,
  validation_status: "warnings",
  approved: true,
  created_at: "2026-12-01T09:00:00Z",
  updated_at: "2026-12-01T09:00:00Z",
  external_ref: null,
  configuration: CONFIG,
  last_validation: {
    status: "warnings",
    checks: [
      {
        id: "audience.review",
        section: "audience",
        severity: "warning",
        message: "1 contact needs review.",
      },
    ],
  },
  current_version: { id: "v1", version_number: 1, matches_configuration: true },
  approved_version_id: "v1",
  audience: {
    snapshot_id: "s1",
    version_number: 1,
    created_at: "2026-12-01T09:00:00Z",
    summary: {
      total: 7,
      eligible: 2,
      excluded: 5,
      review: 0,
      duplicates: 1,
      suppressed: 2,
      consent_unknown: 1,
    },
    source: {},
    hash: "x",
  },
  allowed_actions: ["schedule", "pause", "cancel"],
  editable: true,
  safety: ["Only contacts with consent recorded as granted are eligible."],
  execution: EXEC,
};

function mock(over: Record<string, unknown> = {}) {
  const fake = {
    overview: vi.fn().mockResolvedValue({
      total: 3,
      by_status: { draft: 1, approved: 2 },
      validation: {},
      audience: { eligible: 4, excluded: 9 },
      recent: [],
      execution: EXEC,
    }),
    list: vi.fn().mockResolvedValue([DETAIL]),
    get: vi.fn().mockResolvedValue(DETAIL),
    update: vi.fn().mockResolvedValue(DETAIL),
    act: vi.fn().mockResolvedValue(DETAIL),
    audience: vi.fn().mockResolvedValue({
      snapshot: "s1",
      items: [
        {
          position: 1,
          lead_id: "l1",
          first_name: "Bina",
          phone: "+91••••••••78",
          timezone: "Asia/Kolkata",
          consent: "unknown",
          eligibility: "excluded",
          reasons: [
            {
              code: "consent_unknown",
              text: "Consent not recorded (unknown is never treated as consent)",
            },
          ],
        },
      ],
    }),
    approvals: vi.fn().mockResolvedValue([]),
    activity: vi.fn().mockResolvedValue([]),
    schedulePreview: vi.fn().mockResolvedValue({
      campaign_timezone: "Asia/Kolkata",
      strategy: "contact_local",
      calendar: [],
      buckets: [],
      review: 0,
      note: "Configuration preview only.",
    }),
    ...over,
  };
  vi.spyOn(api, "campaigns").mockReturnValue(fake as unknown as ReturnType<typeof api.campaigns>);
  vi.spyOn(api, "agents").mockReturnValue({
    list: vi.fn().mockResolvedValue([]),
    versions: vi.fn().mockResolvedValue([]),
  } as unknown as ReturnType<typeof api.agents>);
  return fake;
}

describe("Campaigns", () => {
  it("is hidden without campaign access", () => {
    mock();
    renderWithProviders(<CampaignsHome />, "online", { me: me(["tenant.read"]) });
    expect(screen.getByText("Campaigns aren't available for your role")).toBeInTheDocument();
  });

  it("overview shows stored counts and where execution happens", async () => {
    mock();
    renderWithProviders(<CampaignsHome />, "online", { me: me() });
    expect(await screen.findByText(/execution console/)).toBeInTheDocument();
    expect(screen.getByText("4")).toBeInTheDocument();
  });

  it("shows audience reasons and links to the execution console (no numbers here)", async () => {
    mock();
    const user = userEvent.setup();
    renderWithProviders(<CampaignWorkspace campaignId="c1" />, "online", { me: me() });
    await user.click(await screen.findByRole("tab", { name: "3 · Audience" }));
    expect(await screen.findByText(/unknown is never treated as consent/)).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "7 · Monitor" }));
    const exec = screen.getByRole("region", { name: "Execution" });
    expect(within(exec).getByText("approved")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Open execution console/ })).toHaveAttribute(
      "href",
      "/campaigns/c1/execution",
    );
  });

  it("asks before withdrawing an approval on a material change", async () => {
    const fake = mock({
      update: vi
        .fn()
        .mockRejectedValueOnce(
          new ApiError(
            "http",
            "This campaign is approved. Changing it withdraws the approval.",
            409,
            "campaign_change_needs_confirmation",
          ),
        )
        .mockResolvedValueOnce(DETAIL),
    });
    const user = userEvent.setup();
    renderWithProviders(<CampaignWorkspace campaignId="c1" />, "online", { me: me() });
    const objective = await screen.findByLabelText("Objective");
    await user.type(objective, " and trials");
    await user.click(screen.getByRole("button", { name: "Save changes" }));
    const dialog = await screen.findByRole("dialog", { name: "Withdraw approval?" });
    await user.click(within(dialog).getByRole("button", { name: "Change and withdraw approval" }));
    await waitFor(() => expect(fake.update).toHaveBeenCalledTimes(2));
    expect(fake.update.mock.calls[0]![1]).toMatchObject({ confirm_invalidate: false });
    expect(fake.update.mock.calls[1]![1]).toMatchObject({
      confirm_invalidate: true,
      objective: "Book demos and trials",
    });
  });

  it("lifecycle actions follow the allowed transitions and permissions", async () => {
    const fake = mock();
    const user = userEvent.setup();
    renderWithProviders(<CampaignWorkspace campaignId="c1" />, "online", { me: me() });
    await user.click(await screen.findByRole("tab", { name: "6 · Review & approval" }));
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Schedule" }));
    await waitFor(() => expect(fake.act).toHaveBeenCalledWith("c1", "schedule", expect.anything()));
  });
});
