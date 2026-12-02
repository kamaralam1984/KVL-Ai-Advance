"""Agent configuration schema (Phase 10, spec §4), ADR-1001.

One structured document per draft/version. Every field is bounded; free text is
configuration *data* that is later placed under "Business instructions", below the
platform rules, never above them. Unknown keys are rejected.
"""

from __future__ import annotations

from typing import Annotated, Final, Literal

from pydantic import BaseModel, ConfigDict, Field

MAX_CONFIG_BYTES: Final = 64 * 1024
LANGUAGES: Final = ("en", "hi", "multi")

Short = Annotated[str, Field(max_length=200)]
Medium = Annotated[str, Field(max_length=600)]
Long = Annotated[str, Field(max_length=1500)]


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Identity(_M):
    agent_name: Annotated[str, Field(max_length=60)] = ""
    business_name: Short = ""
    organization_context: Medium = ""
    role: Short = ""
    objective: Medium = ""
    audience: Short = ""
    disclosure: Annotated[str, Field(max_length=300)] = ""


class Instructions(_M):
    opening: Medium = ""
    flow: Long = ""
    question_strategy: Medium = ""
    information_goals: Medium = ""
    response_length: Literal["short", "medium"] = "short"
    closing: Medium = ""
    boundaries: Long = ""
    fallback: Medium = ""
    advanced: Annotated[str, Field(max_length=2000)] = ""


class Personality(_M):
    formality: Literal["formal", "balanced", "casual"] = "balanced"
    verbosity: Literal["concise", "balanced", "explanatory"] = "concise"
    energy: Literal["calm", "warm", "enthusiastic"] = "warm"
    directness: Literal["direct", "balanced", "consultative"] = "balanced"
    empathy: Literal["standard", "high"] = "standard"
    humor: bool = False
    use_customer_name: bool = True


class LanguageVariant(_M):
    greeting: Medium = ""
    terminology: Medium = ""


class Language(_M):
    primary: Literal["en", "hi", "multi"] = "multi"
    allowed: Annotated[list[Literal["en", "hi", "multi"]], Field(max_length=3)] = ["en", "hi"]
    switching: Literal["follow_caller", "stay_primary"] = "follow_caller"
    variants: dict[Literal["en", "hi"], LanguageVariant] = {}


class Stage(_M):
    key: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{1,30}$")]
    title: Annotated[str, Field(min_length=1, max_length=80)]
    purpose: Medium = ""
    questions: Annotated[list[Short], Field(max_length=8)] = []
    completion: Short = ""
    skippable: bool = True


class DataField(_M):
    key: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{1,40}$")]
    label: Annotated[str, Field(min_length=1, max_length=80)]
    type: Literal["text", "number", "boolean", "date", "choice"] = "text"
    choices: Annotated[list[Annotated[str, Field(max_length=60)]], Field(max_length=20)] = []
    required: bool = False
    confirm: bool = False  # read back to the caller before treating it as captured


class Goals(_M):
    primary: Medium = ""
    secondary: Annotated[list[Short], Field(max_length=5)] = []
    qualification: Annotated[list[Short], Field(max_length=10)] = []
    fields: Annotated[list[DataField], Field(max_length=20)] = []


class Knowledge(_M):
    collection_ids: Annotated[list[str], Field(max_length=10)] = []
    max_evidence: Annotated[int, Field(ge=1, le=4)] = 4
    no_answer: Literal["say_unknown_offer_followup", "say_unknown"] = "say_unknown_offer_followup"


class Policy(_M):
    max_duration_s: Annotated[int, Field(ge=60, le=1800)] = 600
    max_silence_prompts: Annotated[int, Field(ge=0, le=5)] = 2
    misunderstanding_threshold: Annotated[int, Field(ge=1, le=5)] = 3
    allowed_topics: Annotated[list[Short], Field(max_length=15)] = []
    prohibited_topics: Annotated[list[Short], Field(max_length=15)] = []


class Handoff(_M):
    action: Literal["end_and_flag"] = "end_and_flag"
    on_request_for_human: bool = True
    on_repeated_misunderstanding: bool = True
    on_prohibited_topic: bool = True
    message: Annotated[str, Field(max_length=300)] = (
        "I'll ask a member of our team to follow up with you. Thank you for your time."
    )


_UUID = r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"


class VoiceBinding(_M):
    """Phase 11: a published voice profile version. Pinned: later profile versions do
    not change this agent until the binding is updated and the agent republished."""

    profile_id: Annotated[str, Field(pattern=_UUID)] | None = None
    version_id: Annotated[str, Field(pattern=_UUID)] | None = None


class AgentConfig(_M):
    schema_version: Literal[1] = 1
    identity: Identity = Identity()
    instructions: Instructions = Instructions()
    personality: Personality = Personality()
    language: Language = Language()
    stages: Annotated[list[Stage], Field(max_length=12)] = []
    goals: Goals = Goals()
    knowledge: Knowledge = Knowledge()
    tools: Annotated[list[str], Field(max_length=10)] = []
    policy: Policy = Policy()
    handoff: Handoff = Handoff()
    voice: VoiceBinding = VoiceBinding()
    output: Literal["conversational"] = "conversational"


# Fixed, reviewed wording for each personality value: free text cannot add styles.
PERSONALITY_TEXT: Final = {
    "formality": {
        "formal": "Use a formal, respectful register (for Hindi, use 'aap').",
        "balanced": "Be polite and natural, neither stiff nor overly casual.",
        "casual": "Be friendly and relaxed while staying respectful.",
    },
    "verbosity": {
        "concise": "Keep answers to the point.",
        "balanced": "Give enough detail to be clear, no more.",
        "explanatory": "Explain briefly why, when it helps the caller decide.",
    },
    "energy": {
        "calm": "Sound calm and steady.",
        "warm": "Sound warm and approachable.",
        "enthusiastic": "Sound positive and upbeat, without exaggerating or over-promising.",
    },
    "directness": {
        "direct": "State answers and next steps directly.",
        "balanced": "Balance direct answers with checking the caller's needs.",
        "consultative": "Ask about the caller's situation before recommending anything.",
    },
    "empathy": {
        "standard": "Acknowledge concerns politely.",
        "high": "Acknowledge feelings and concerns explicitly before answering.",
    },
}
