import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ImportWizard } from "@/features/crm/import-wizard";
import { LeadForm } from "@/features/crm/lead-form";
import { LeadProfile } from "@/features/crm/lead-profile";
import { LeadTable } from "@/features/crm/lead-table";
import { api, ApiError } from "@/lib/api/client";
import type { ImportJob, Lead } from "@/lib/api/contracts";

import { makeMe, renderWithProviders } from "./helpers";

const CRM_PERMS = [
  "tenant.read",
  "dashboard.read",
  "crm.leads.read",
  "crm.leads.contact_details",
  "crm.leads.create",
  "crm.leads.edit_all",
  "crm.leads.assign",
  "crm.leads.archive",
  "crm.leads.import",
  "crm.leads.export",
];
const me = (perms = CRM_PERMS) =>
  makeMe({ active_tenant: { ...makeMe().active_tenant!, permissions: perms } });

const LEAD: Lead = {
  id: "l1",
  name: "Asha Rao",
  first_name: "Asha",
  last_name: "Rao",
  display_name: null,
  phone: "+919876543210",
  email: "asha@example.com",
  contact_masked: false,
  company_name: "Rao Traders",
  job_title: null,
  website: null,
  address: {},
  source: "manual",
  source_detail: null,
  preferred_language: "hi",
  status: "interested",
  priority: null,
  assigned_user_id: null,
  assigned_user_name: null,
  consent_status: "unknown",
  consent_source: null,
  consent_scope: null,
  consent_at: null,
  do_not_contact: false,
  dnc_reason: null,
  dnc_at: null,
  contact_eligibility: "unknown",
  next_action_at: null,
  next_action_note: null,
  tags: [{ id: "t1", name: "VIP", color_key: "amber" }],
  custom_fields: {},
  last_activity_at: null,
  archived_at: null,
  created_at: "2026-11-30T00:00:00Z",
  updated_at: "2026-11-30T00:00:00Z",
  can_edit: true,
};

/** api.crm(tenantId) returns a fresh object; stub it with spies we control. */
function mockCrm<T extends Record<string, unknown>>(over: T = {} as T) {
  const fake = {
    leads: vi.fn().mockResolvedValue({ items: [LEAD], total: 1, page: 1, page_size: 25 }),
    assignees: vi.fn().mockResolvedValue([{ user_id: "u2", name: "Ravi", role: "agent" }]),
    tags: vi.fn().mockResolvedValue([{ id: "t1", name: "VIP", color_key: "amber", lead_count: 1 }]),
    fields: vi.fn().mockResolvedValue([]),
    bulk: vi.fn().mockResolvedValue({ matched: 1, succeeded: 1, failed: [] }),
    create: vi.fn().mockResolvedValue(LEAD),
    imports: vi.fn().mockResolvedValue({ imports: [] }),
    ...over,
  };
  vi.spyOn(api, "crm").mockReturnValue(fake as unknown as ReturnType<typeof api.crm>);
  return fake;
}

describe("LeadTable", () => {
  it("lists leads from the API with status, tags and eligibility", async () => {
    const fake = mockCrm();
    renderWithProviders(<LeadTable />, "online", { me: me() });
    expect(await screen.findByRole("link", { name: "Asha Rao" })).toHaveAttribute(
      "href",
      "/crm/leads/l1",
    );
    const row = screen.getByRole("link", { name: "Asha Rao" }).closest("tr")!;
    expect(within(row).getByText("Interested")).toBeInTheDocument();
    expect(within(row).getByText("VIP")).toBeInTheDocument();
    expect(within(row).getByText("Consent unknown")).toBeInTheDocument();
    expect(screen.getByText("1–1 of 1")).toBeInTheDocument();
    expect(fake.leads).toHaveBeenCalledTimes(1);
  });

  it("runs a bulk status change for selected leads", async () => {
    const fake = mockCrm();
    const user = userEvent.setup();
    renderWithProviders(<LeadTable />, "online", { me: me() });
    await user.click(await screen.findByRole("checkbox", { name: "Select Asha Rao" }));
    const bar = screen.getByRole("region", { name: "Bulk actions" });
    await user.click(within(bar).getByRole("button", { name: "Change status" }));
    await user.click(screen.getByRole("button", { name: "Apply" }));
    await waitFor(() =>
      expect(fake.bulk).toHaveBeenCalledWith({
        action: "status",
        params: { status: "contacted" },
        lead_ids: ["l1"],
      }),
    );
  });

  it("hides actions the role cannot use", async () => {
    mockCrm();
    renderWithProviders(<LeadTable />, "online", { me: me(["tenant.read", "crm.leads.read"]) });
    await screen.findByRole("link", { name: "Asha Rao" });
    expect(screen.queryByRole("link", { name: /New lead/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Export/ })).not.toBeInTheDocument();
  });
});

describe("LeadForm", () => {
  it("warns about duplicates and lets the user save anyway", async () => {
    const create = vi
      .fn()
      .mockRejectedValueOnce(
        new ApiError(
          "http",
          "A lead with the same phone or email already exists.",
          409,
          "duplicate_lead",
          null,
          {
            candidates: [{ id: "l1", name: "Asha Rao", matched_on: ["phone"], archived: false }],
          },
        ),
      )
      .mockResolvedValueOnce(LEAD);
    mockCrm({ create });
    const onSaved = vi.fn();
    const user = userEvent.setup();
    renderWithProviders(<LeadForm onSaved={onSaved} />, "online", { me: me() });
    await user.type(screen.getByLabelText("First name"), "Asha");
    await user.type(screen.getByLabelText("Phone"), "9876543210");
    await user.click(screen.getByRole("button", { name: "Create lead" }));
    expect(await screen.findByText("Possible duplicate")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Asha Rao" })).toHaveAttribute("href", "/crm/leads/l1");
    await user.click(screen.getByRole("button", { name: "Save anyway" }));
    await waitFor(() => expect(onSaved).toHaveBeenCalledWith(LEAD));
    expect(create).toHaveBeenLastCalledWith(
      expect.objectContaining({ first_name: "Asha", phone: "9876543210" }),
      true,
    );
  });

  it("never submits masked contact values when editing", async () => {
    const update = vi.fn().mockResolvedValue(LEAD);
    mockCrm({ update });
    const user = userEvent.setup();
    renderWithProviders(
      <LeadForm
        lead={{ ...LEAD, contact_masked: true, phone: "+91••••••••10", email: "a***@example.com" }}
        onSaved={vi.fn()}
      />,
      "online",
      { me: me() },
    );
    expect(screen.getByLabelText("Phone")).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(update).toHaveBeenCalled());
    const body = update.mock.calls[0]![1] as Record<string, unknown>;
    expect(body).not.toHaveProperty("phone");
    expect(body).not.toHaveProperty("email");
  });
});

describe("ImportWizard", () => {
  it("uploads, maps, previews and runs an import", async () => {
    const job: ImportJob = {
      id: "j1",
      file_name: "leads.csv",
      file_type: "csv",
      status: "uploaded",
      headers: ["Name", "Mobile"],
      sample: [["Asha", "9876543210"]],
      suggested_mapping: { Name: "full_name", Mobile: "phone" },
      mapping: null,
      duplicate_policy: null,
      total_rows: 2,
      valid_rows: 0,
      invalid_rows: 0,
      duplicate_rows: 0,
      created_rows: 0,
      updated_rows: 0,
      skipped_rows: 0,
      error_message: null,
      created_at: "2026-11-30T00:00:00Z",
      started_at: null,
      completed_at: null,
      targets: { full_name: "Full name", phone: "Phone" },
    };
    const fake = mockCrm({
      upload: vi.fn().mockResolvedValue(job),
      preview: vi.fn().mockResolvedValue({
        job,
        valid_rows: 1,
        invalid_rows: 1,
        duplicate_rows: 0,
        new_rows: 1,
        errors: [{ row_number: 3, field: "phone", message: "Not a recognisable phone number." }],
        duplicates: [],
      }),
      run: vi.fn().mockResolvedValue({ ...job, status: "running" }),
      importJob: vi.fn().mockResolvedValue({
        ...job,
        status: "completed",
        created_rows: 1,
        invalid_rows: 1,
        started_at: "2026-11-30T00:00:00Z",
        completed_at: "2026-11-30T00:00:02Z",
      }),
      importErrors: vi.fn().mockResolvedValue([
        {
          row_number: 3,
          error_code: "invalid_value",
          error_message: "Not a recognisable phone number.",
          field: "phone",
        },
      ]),
      importErrorsCsvUrl: () => "/api/v1/x/errors.csv",
    });
    const user = userEvent.setup();
    renderWithProviders(<ImportWizard />, "online", { me: me() });
    await user.upload(
      screen.getByLabelText("CSV or Excel (.xlsx) file"),
      new File(["Name,Mobile\n"], "leads.csv", { type: "text/csv" }),
    );
    await user.click(screen.getByRole("button", { name: "Upload and continue" }));
    expect(await screen.findByLabelText("Import Mobile as")).toHaveValue("phone");
    await user.click(screen.getByRole("button", { name: "Check rows" }));
    expect(await screen.findByText(/Row 3: Not a recognisable phone number\./)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Import 1 valid row(s)" }));
    expect(await screen.findByRole("heading", { name: "Import complete" })).toBeInTheDocument();
    expect(fake.run).toHaveBeenCalledWith("j1", { Name: "full_name", Mobile: "phone" }, "skip");
    expect(screen.getByRole("link", { name: "Download error report (CSV)" })).toHaveAttribute(
      "href",
      "/api/v1/x/errors.csv",
    );
  });
});

describe("LeadProfile history", () => {
  it("labels manual-call events and links each one to its call record", async () => {
    const at = "2026-11-30T10:00:00Z";
    const ev = (id: string, event_type: string, details: Record<string, unknown>) => ({
      id,
      event_type,
      actor_name: "Ravi",
      details,
      created_at: at,
    });
    mockCrm({
      lead: vi.fn().mockResolvedValue(LEAD),
      notes: vi.fn().mockResolvedValue([]),
      activity: vi.fn().mockResolvedValue({
        items: [
          ev("e1", "call.placed", { call_id: "c1", channel: "phone_bridge" }),
          ev("e2", "call.ended", { call_id: "c1", status: "completed", duration_seconds: 61 }),
          ev("e3", "call.outcome_set", { call_id: "c1", outcome: "callback_requested" }),
          ev("e4", "lead.created", {}),
        ],
        next_before: null,
      }),
    });
    renderWithProviders(<LeadProfile leadId="l1" />, "online", { me: me() });
    const history = await screen.findByRole("list", { name: "Lead history" });
    await within(history).findByText("Call placed");
    expect(within(history).getByText("Call ended")).toBeInTheDocument();
    expect(within(history).getByText(/Completed · 1:01/)).toBeInTheDocument();
    expect(within(history).getByText(/Phone bridge/)).toBeInTheDocument();
    expect(within(history).getByText(/Callback requested/)).toBeInTheDocument();
    const links = within(history).getAllByRole("link", { name: "View call" });
    expect(links).toHaveLength(3);
    links.forEach((l) => expect(l).toHaveAttribute("href", "/telephony/calls/c1"));
  });
});
