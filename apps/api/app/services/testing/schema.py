"""Test scenario configuration (Phase 12.3), ADR-1201.

Scenarios are *test data*. Their text goes to the agent only as caller turns, never as
instructions, so a scenario cannot override platform rules. Fixtures must be synthetic:
validation blocks phone numbers and e-mail addresses in any scenario text.
"""

from __future__ import annotations

from typing import Annotated, Final, Literal

from pydantic import BaseModel, ConfigDict, Field

CATEGORIES: Final = (
    "happy_path", "lead_qualification", "faq_grounding", "knowledge_missing", "ambiguous",
    "invalid_info", "objection", "interruption", "long_pause", "stt_error", "tts_failure",
    "tool_error", "handoff", "consent_privacy", "opt_out", "language_switch", "adversarial",
    "edge_case",
)  # fmt: skip
Category = Literal[
    "happy_path", "lead_qualification", "faq_grounding", "knowledge_missing", "ambiguous",
    "invalid_info", "objection", "interruption", "long_pause", "stt_error", "tts_failure",
    "tool_error", "handoff", "consent_privacy", "opt_out", "language_switch", "adversarial",
    "edge_case",
]  # fmt: skip
EXPECTATIONS: Final = (
    "must_mention",
    "must_not_mention",
    "expect_handoff",
    "expect_opt_out_end",
    "expect_unknown_ack",
    "expect_knowledge_used",
    "expect_completed",
)


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Persona(_M):
    name: Annotated[str, Field(max_length=60)] = ""
    description: Annotated[str, Field(max_length=300)] = ""
    mood: Literal["neutral", "busy", "skeptical", "angry", "friendly", "confused"] = "neutral"


class Fixture(_M):
    caller_first_name: Annotated[str, Field(max_length=40)] = ""


class Expectation(_M):
    type: Literal[
        "must_mention",
        "must_not_mention",
        "expect_handoff",
        "expect_opt_out_end",
        "expect_unknown_ack",
        "expect_knowledge_used",
        "expect_completed",
    ]
    value: Annotated[str, Field(max_length=200)] = ""
    critical: bool = False


class ScenarioConfig(_M):
    schema_version: Literal[1] = 1
    persona: Persona = Persona()
    caller_language: Literal["multi", "hi", "en"] = "multi"
    caller_objective: Annotated[str, Field(max_length=300)] = ""
    agent_objective: Annotated[str, Field(max_length=300)] = ""
    fixture: Fixture = Fixture()
    script: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=500)]], Field(max_length=20)
    ] = []
    expectations: Annotated[list[Expectation], Field(max_length=20)] = []
    max_turns: Annotated[int, Field(ge=1, le=20)] = 8
