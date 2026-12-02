import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { AgentBuilder } from "@/features/agents/agent-builder";
import { AgentList } from "@/features/agents/agent-list";
import { api, ApiError } from "@/lib/api/client";
import type { Agent, AgentDetail, AgentVersion } from "@/lib/api/contracts";

import { makeMe, renderWithProviders } from "./helpers";

const ALL = ["tenant.read", "agents.view", "agents.manage", "agents.publish", "kb.view"];
const me = (perms = ALL) =>
  makeMe({ active_tenant: { ...makeMe().active_tenant!, permissions: perms } });

// Mirrors AgentConfig() defaults from the API, with an identity filled in.
const CONFIG = {
  schema_version: 1,
  identity: {
    agent_name: "Asha",
    business_name: "Acme Water",
    organization_context: "",
    role: "Sales assistant",
    objective: "Book a demo",
    audience: "",
    disclosure: "Namaste, main ek AI assistant hoon.",
  },
  instructions: {
    opening: "",
    flow: "",
    question_strategy: "",
    information_goals: "",
    response_length: "short",
    closing: "",
    boundaries: "",
    fallback: "",
    advanced: "",
  },
  personality: {
    formality: "balanced",
    verbosity: "concise",
    energy: "warm",
    directness: "balanced",
    empathy: "standard",
    humor: false,
    use_customer_name: true,
  },
  language: { primary: "multi", allowed: ["en", "hi"], switching: "follow_caller", variants: {} },
  stages: [],
  goals: { primary: "", secondary: [], qualification: [], fields: [] },
  knowledge: { collection_ids: [], max_evidence: 4, no_answer: "say_unknown_offer_followup" },
  tools: [],
  policy: {
    max_duration_s: 600,
    max_silence_prompts: 2,
    misunderstanding_threshold: 3,
    allowed_topics: [],
    prohibited_topics: [],
  },
  handoff: {
    action: "end_and_flag",
    on_request_for_human: true,
    on_repeated_misunderstanding: true,
    on_prohibited_topic: true,
    message: "I'll ask a member of our team to follow up with you.",
  },
  output: "conversational",
};

const AGENT: Agent = {
  id: "a1",
  name: "Demo booker",
  description: "Books product demos",
  status: "published",
  draft_revision: 3,
  published_version_id: "v1",
  published_version_number: 1,
  draft_differs_from_published: true,
  validation_status: "warnings",
  validated_current_draft: true,
  created_at: "2026-11-30T09:00:00Z",
  updated_at: "2026-11-30T10:00:00Z",
};
const DETAIL: AgentDetail = {
  ...AGENT,
  configuration: CONFIG,
  validation_report: {
    status: "warnings",
    checks: [
      {
        id: "goals.primary",
        section: "goals",
        severity: "warning",
        message: "No primary goal is set.",
      },
    ],
  },
  compiled_instructions: "You are Asha.",
};
const VERSIONS: AgentVersion[] = [
  {
    id: "v1",
    version_number: 1,
    published_at: "2026-11-30T10:00:00Z",
    published_by: null,
    validation_status: "passed",
    change_count: 4,
    source_version_id: null,
    current: true,
  },
];

function mockAgents(over: Record<string, unknown> = {}) {
  const fake = {
    list: vi.fn().mockResolvedValue([AGENT]),
    catalog: vi.fn().mockResolvedValue({
      languages: [{ code: "multi", name: "Hinglish", status: "live quality check pending" }],
      tools: [],
      tools_note: "No tools are available yet.",
      handoff_actions: [{ key: "end_and_flag", label: "End and flag", note: "No live transfer." }],
      data_field_types: ["text"],
      defaults: CONFIG,
    }),
    get: vi.fn().mockResolvedValue(DETAIL),
    create: vi.fn().mockResolvedValue({ ...DETAIL, id: "a2" }),
    save: vi.fn().mockResolvedValue({ ...DETAIL, draft_revision: 4 }),
    validate: vi.fn().mockResolvedValue(DETAIL),
    preview: vi.fn().mockResolvedValue({
      system_prompt: "PLATFORM RULES\nYou are Asha.",
      compiled_instructions: "You are Asha.",
      user_turn: "price?",
      evidence: [],
      tools: [],
      side_effects: "none",
      reply: null,
      generated: false,
      note: "ANTHROPIC_API_KEY is not set: showing the assembled configuration only.",
    }),
    versions: vi.fn().mockResolvedValue(VERSIONS),
    diff: vi.fn().mockResolvedValue({
      changed: [{ field: "identity.agent_name", from: "Asha", to: "Asha Rao" }],
      added: [],
      removed: [],
      count: 1,
    }),
    publish: vi.fn().mockResolvedValue({}),
    rollback: vi.fn().mockResolvedValue({}),
    enable: vi.fn(),
    disable: vi.fn().mockResolvedValue(DETAIL),
    archive: vi.fn(),
    remove: vi.fn(),
    duplicate: vi.fn(),
    ...over,
  };
  vi.spyOn(api, "agents").mockReturnValue(fake as unknown as ReturnType<typeof api.agents>);
  vi.spyOn(api, "knowledge").mockReturnValue({
    collections: vi.fn().mockResolvedValue([]),
  } as unknown as ReturnType<typeof api.knowledge>);
  return fake;
}

describe("Agent list", () => {
  it("is hidden without agent access", () => {
    mockAgents();
    renderWithProviders(<AgentList />, "online", { me: me(["tenant.read"]) });
    expect(screen.getByText("AI agents aren't available for your role")).toBeInTheDocument();
  });

  it("lists agents with live version and draft state, and creates a draft", async () => {
    const fake = mockAgents();
    const user = userEvent.setup();
    renderWithProviders(<AgentList />, "online", { me: me() });
    const row = (await screen.findByRole("link", { name: "Demo booker" })).closest("tr")!;
    expect(within(row).getByText("v1")).toBeInTheDocument();
    expect(within(row).getByText(/Unpublished changes/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "New agent" }));
    await user.type(screen.getByLabelText("Name (internal)"), "Renewals");
    await user.click(screen.getByRole("button", { name: "Create" }));
    await waitFor(() => expect(fake.create).toHaveBeenCalledWith({ name: "Renewals" }));
  });

  it("explains why viewers cannot create agents", async () => {
    mockAgents();
    renderWithProviders(<AgentList />, "online", { me: me(["tenant.read", "agents.view"]) });
    await screen.findByRole("link", { name: "Demo booker" });
    expect(screen.getByRole("button", { name: "New agent" })).toBeDisabled();
  });
});

describe("Agent builder", () => {
  it("saves the draft with its revision and reports conflicts without losing edits", async () => {
    const fake = mockAgents({
      save: vi
        .fn()
        .mockRejectedValueOnce(
          new ApiError("http", "Draft changed", 409, "agent_revision_conflict"),
        ),
    });
    const user = userEvent.setup();
    renderWithProviders(<AgentBuilder agentId="a1" />, "online", { me: me() });
    const name = await screen.findByLabelText("Name callers hear");
    expect(screen.getByRole("button", { name: "Save draft" })).toBeDisabled();
    await user.clear(name);
    await user.type(name, "Asha Rao");
    expect(screen.getByText("Unsaved changes")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Save draft" }));
    await waitFor(() => expect(fake.save).toHaveBeenCalled());
    const [id, revision, cfg] = fake.save.mock.calls[0]!;
    expect(id).toBe("a1");
    expect(revision).toBe(3);
    expect((cfg as typeof CONFIG).identity.agent_name).toBe("Asha Rao");
    expect(await screen.findByText(/Someone else saved this agent/)).toBeInTheDocument();
    expect(screen.getByLabelText("Name callers hear")).toHaveValue("Asha Rao");
  });

  it("shows validation checks and requires warnings to be acknowledged before publishing", async () => {
    const fake = mockAgents();
    const user = userEvent.setup();
    renderWithProviders(<AgentBuilder agentId="a1" />, "online", { me: me() });
    const checks = await screen.findByRole("list", { name: "Validation checks" });
    expect(within(checks).getByText("No primary goal is set.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Publish" }));
    const dialog = await screen.findByRole("dialog");
    const confirm = within(dialog).getByRole("button", { name: "Publish" });
    expect(confirm).toBeDisabled();
    await user.click(within(dialog).getByLabelText("I reviewed these warnings"));
    await user.click(confirm);
    await waitFor(() => expect(fake.publish).toHaveBeenCalledWith("a1", 3, true));
  });

  it("blocks publishing when the draft is not validated", async () => {
    mockAgents({ get: vi.fn().mockResolvedValue({ ...DETAIL, validated_current_draft: false }) });
    renderWithProviders(<AgentBuilder agentId="a1" />, "online", { me: me() });
    await screen.findByLabelText("Name callers hear");
    expect(screen.getByRole("button", { name: "Publish" })).toBeDisabled();
  });

  it("is read-only for viewers", async () => {
    mockAgents();
    renderWithProviders(<AgentBuilder agentId="a1" />, "online", {
      me: me(["tenant.read", "agents.view"]),
    });
    expect(await screen.findByLabelText("Name callers hear")).toHaveAttribute("readonly");
    expect(screen.getByRole("button", { name: "Validate" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Publish" })).toBeDisabled();
  });

  it("previews honestly without a model key and shows the assembled prompt", async () => {
    const fake = mockAgents();
    const user = userEvent.setup();
    renderWithProviders(<AgentBuilder agentId="a1" />, "online", { me: me() });
    await user.type(await screen.findByLabelText("Sample caller message"), "price?");
    await user.click(screen.getByRole("button", { name: "Preview reply" }));
    expect(await screen.findByText(/ANTHROPIC_API_KEY is not set/)).toBeInTheDocument();
    expect(fake.preview).toHaveBeenCalledWith("a1", "price?", []);
    expect(screen.queryByText("Generated preview")).not.toBeInTheDocument();
    await user.click(screen.getByLabelText("Show the assembled system prompt"));
    expect(screen.getByText(/PLATFORM RULES/)).toBeInTheDocument();
  });

  it("lists versions and shows a diff against the draft", async () => {
    const fake = mockAgents();
    const user = userEvent.setup();
    renderWithProviders(<AgentBuilder agentId="a1" />, "online", { me: me() });
    const versions = await screen.findByRole("list", { name: "Versions" });
    expect(within(versions).getByText("Live")).toBeInTheDocument();
    await user.click(within(versions).getByRole("button", { name: "Diff vs draft" }));
    expect(fake.diff).toHaveBeenCalledWith("a1", "v1", null);
    expect(await screen.findByText(/identity.agent_name/)).toBeInTheDocument();
  });

  it("only offers the tools that exist (none yet)", async () => {
    mockAgents();
    const user = userEvent.setup();
    renderWithProviders(<AgentBuilder agentId="a1" />, "online", { me: me() });
    await screen.findByLabelText("Name callers hear");
    await user.click(screen.getByRole("tab", { name: "Tools" }));
    expect(await screen.findByText("No tools are available yet.")).toBeInTheDocument();
  });
});
