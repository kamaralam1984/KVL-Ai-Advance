import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { WorkflowBuilder } from "@/features/workflows/builder";
import { api } from "@/lib/api/client";

import { makeMe, renderWithProviders } from "./helpers";

const PERMS = [
  "tenant.read",
  "workflow.read",
  "workflow.edit",
  "workflow.test",
  "workflow.publish",
  "workflow.pause",
];
const me = () => makeMe({ active_tenant: { ...makeMe().active_tenant!, permissions: PERMS } });

const DETAIL = {
  id: "w1",
  name: "Tag web leads",
  description: null,
  status: "draft",
  category: "crm",
  owner: "Asha",
  draft_revision: 3,
  trigger: "event",
  published_version: null,
  last_run_at: null,
  runs_7d: {},
  updated_at: "2026-12-02T10:00:00Z",
  draft: {
    trigger: { type: "event", event: "lead.created" },
    start: "a1",
    nodes: [
      {
        key: "a1",
        type: "action",
        action: "http.post",
        config: { endpoint_id: "e1" },
        next: { default: "end" },
      },
      { key: "end", type: "end" },
    ],
  },
  validation: {
    errors: ["a1: “fields” is required."],
    warnings: [],
    sensitive: ["a1: Send to a registered endpoint"],
  },
  versions: [],
  webhook: null,
  schedule: null,
};
const CATALOG = {
  triggers: [
    {
      event: "lead.created",
      label: "Lead created",
      module: "crm",
      fields: ["lead_id", "status", "source"],
    },
  ],
  actions: [
    {
      key: "http.post",
      label: "Send to a registered endpoint",
      category: "Integrations",
      needs: null,
      sensitive: true,
      config: { endpoint_id: "endpoint", fields: "field_list" },
    },
  ],
  operators: ["equals", "contains"],
  not_offered: [],
};

afterEach(() => vi.restoreAllMocks());

describe("Workflow builder", () => {
  it("shows validation, blocks publishing on errors and tests without side effects", async () => {
    const fake = {
      get: vi.fn().mockResolvedValue(DETAIL),
      catalog: vi.fn().mockResolvedValue(CATALOG),
      test: vi.fn().mockResolvedValue({
        matched: true,
        trace: [
          { key: "a1", label: "a1", result: "would run", detail: { dry_run: true } },
          { key: "end", label: "end", result: "end" },
        ],
      }),
      saveDraft: vi.fn(),
      publish: vi.fn(),
    };
    vi.spyOn(api, "workflows").mockReturnValue(fake as unknown as ReturnType<typeof api.workflows>);
    const user = userEvent.setup();
    renderWithProviders(<WorkflowBuilder id="w1" />, "online", { me: me() });
    expect(await screen.findByText(/“fields” is required/)).toBeInTheDocument();
    expect(screen.getByText("a1: Send to a registered endpoint")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Publish" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Run test" }));
    expect(await screen.findByText(/would run/)).toBeInTheDocument();
    expect(fake.test).toHaveBeenCalled();
    expect(fake.publish).not.toHaveBeenCalled();
  });
});
