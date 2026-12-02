/** Mirrors apps/api/app/services/agents/schema.py (the server validates everything). */
export interface AgentConfig {
  schema_version: 1;
  identity: {
    agent_name: string;
    business_name: string;
    organization_context: string;
    role: string;
    objective: string;
    audience: string;
    disclosure: string;
  };
  instructions: {
    opening: string;
    flow: string;
    question_strategy: string;
    information_goals: string;
    response_length: "short" | "medium";
    closing: string;
    boundaries: string;
    fallback: string;
    advanced: string;
  };
  personality: {
    formality: "formal" | "balanced" | "casual";
    verbosity: "concise" | "balanced" | "explanatory";
    energy: "calm" | "warm" | "enthusiastic";
    directness: "direct" | "balanced" | "consultative";
    empathy: "standard" | "high";
    humor: boolean;
    use_customer_name: boolean;
  };
  language: {
    primary: "en" | "hi" | "multi";
    allowed: ("en" | "hi" | "multi")[];
    switching: "follow_caller" | "stay_primary";
    variants: Partial<Record<"en" | "hi", { greeting: string; terminology: string }>>;
  };
  stages: {
    key: string;
    title: string;
    purpose: string;
    questions: string[];
    completion: string;
    skippable: boolean;
  }[];
  goals: {
    primary: string;
    secondary: string[];
    qualification: string[];
    fields: {
      key: string;
      label: string;
      type: "text" | "number" | "boolean" | "date" | "choice";
      choices: string[];
      required: boolean;
      confirm: boolean;
    }[];
  };
  knowledge: {
    collection_ids: string[];
    max_evidence: number;
    no_answer: "say_unknown_offer_followup" | "say_unknown";
  };
  tools: string[];
  policy: {
    max_duration_s: number;
    max_silence_prompts: number;
    misunderstanding_threshold: number;
    allowed_topics: string[];
    prohibited_topics: string[];
  };
  handoff: {
    action: "end_and_flag";
    on_request_for_human: boolean;
    on_repeated_misunderstanding: boolean;
    on_prohibited_topic: boolean;
    message: string;
  };
  /** Phase 11: a pinned voice profile version (null = voice chosen per call). */
  voice?: { profile_id: string | null; version_id: string | null };
  output: "conversational";
}

export const STATUS_TONE: Record<string, "neutral" | "success" | "warning" | "danger" | "info"> = {
  draft: "neutral",
  published: "success",
  disabled: "warning",
  archived: "neutral",
};

/** One value per line <-> string[] (empty lines dropped). */
export const lines = {
  toText: (xs: string[]) => xs.join("\n"),
  fromText: (s: string) =>
    s
      .split("\n")
      .map((x) => x.trim())
      .filter(Boolean),
};
