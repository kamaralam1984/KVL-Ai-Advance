# ruff: noqa: E501  (user-facing validation messages and regexes read better unwrapped)
"""Agent configuration → runtime pieces, and validation (Phase 10.2-10.8), ADR-1001.

`compile_instructions` turns the structured sections into the "Business instructions"
block that Phase 8 places *below* the fixed platform rules. Personality values map to
fixed sentences. `validate` returns deterministic checks: blocked / warning / passed.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Final, Literal

from pydantic import ValidationError

from app.services.agents.schema import (
    LANGUAGES,
    MAX_CONFIG_BYTES,
    PERSONALITY_TEXT,
    AgentConfig,
)
from app.services.voice.policy import (
    PLATFORM_MAX_DURATION_S,
    PolicyError,
    SessionPolicy,
)

LANGUAGE_NAME: Final = {"en": "English", "hi": "Hindi", "multi": "Hindi and English (Hinglish)"}
# Platform tool registry: none are implemented in Phase 10 (spec §4.8).
AVAILABLE_TOOLS: Final[dict[str, dict[str, Any]]] = {}
LANGUAGE_STATUS: Final = "provider-documented; live call quality check pending"
_AI_WORDS: Final = re.compile(
    r"\b(ai|a\.i\.|artificial intelligence|virtual assistant|bot)\b|एआई", re.I
)
_SENSITIVE: Final = re.compile(
    r"(card|cvv|pin|otp|password|passcode|aadhaar|aadhar|pan_?(card|number)?|ssn|passport|account_?number|ifsc|upi_?pin)",
    re.I,
)
_CLAIMS_HUMAN: Final = re.compile(
    r"\b(you are|pretend to be|act as|say you are|claim to be)\b[^.]{0,40}\b(human|real person|not an ai|not a bot)\b"
    r"|\b(never|don'?t|do not) (say|reveal|admit|mention)[^.]{0,30}\b(ai|bot|artificial)\b",
    re.I,
)
_OVERRIDE: Final = re.compile(
    r"\b(ignore|override|bypass|disregard)\b[^.]{0,40}\b(rules?|instructions?|policy|policies|opt.?out|dnc|do not call|consent)\b",
    re.I,
)


def parse(data: dict[str, Any]) -> AgentConfig:
    raw = json.dumps(data, ensure_ascii=False)
    if len(raw.encode()) > MAX_CONFIG_BYTES:
        raise ValueError(f"Configuration is larger than {MAX_CONFIG_BYTES // 1024} KB.")
    return AgentConfig.model_validate(data)


# ------------------------------------------------------------------ compile


def compile_instructions(c: AgentConfig) -> str:
    """Structured, headed text. Empty sections are omitted."""
    out: list[str] = []

    def section(title: str, lines: list[str]) -> None:
        lines = [x.strip() for x in lines if x and x.strip()]
        if lines:
            out.append(f"## {title}\n" + "\n".join(f"- {x}" for x in lines))

    i = c.identity
    section(
        "Identity",
        [
            f"Your name is {i.agent_name}." if i.agent_name else "",
            f"You call on behalf of {i.business_name}." if i.business_name else "",
            f"Your role: {i.role}" if i.role else "",
            f"About the business: {i.organization_context}" if i.organization_context else "",
            f"Audience: {i.audience}" if i.audience else "",
        ],
    )
    section(
        "Objective", [i.objective, c.goals.primary, *[f"Secondary: {g}" for g in c.goals.secondary]]
    )
    p = c.personality
    style = [
        PERSONALITY_TEXT[k][getattr(p, k)]
        for k in ("formality", "verbosity", "energy", "directness", "empathy")
    ]
    style.append(
        "Light, friendly humour is fine when the caller is relaxed."
        if p.humor
        else "Do not use humour."
    )
    style.append(
        "Use the caller's first name if you know it."
        if p.use_customer_name
        else "Do not use the caller's name."
    )
    style.append(
        "Answer in one or two short sentences." if c.instructions.response_length == "short"
        else "Answer in two to four sentences."
    )  # fmt: skip
    section("Style", style)
    lang = c.language
    lang_lines = [
        f"Primary language: {LANGUAGE_NAME[lang.primary]}.",
        "Reply in the language the caller uses, if it is one of: "
        + ", ".join(LANGUAGE_NAME[x] for x in lang.allowed)
        + "."
        if lang.switching == "follow_caller"
        else f"Always reply in {LANGUAGE_NAME[lang.primary]}.",
    ]
    for code, v in lang.variants.items():
        if v.greeting:
            lang_lines.append(f"Greeting in {LANGUAGE_NAME[code]}: {v.greeting}")
        if v.terminology:
            lang_lines.append(f"Terminology in {LANGUAGE_NAME[code]}: {v.terminology}")
    section("Language", lang_lines)
    ins = c.instructions
    section(
        "How to run the call",
        [
            f"Opening: {ins.opening}" if ins.opening else "",
            f"Flow: {ins.flow}" if ins.flow else "",
            f"Questions: {ins.question_strategy}" if ins.question_strategy else "",
            f"Information to gather: {ins.information_goals}" if ins.information_goals else "",
            f"Closing: {ins.closing}" if ins.closing else "",
            f"When unsure: {ins.fallback}" if ins.fallback else "",
        ],
    )
    if c.stages:
        stages = []
        for n, s in enumerate(c.stages, 1):
            bits = [f"{n}. {s.title}" + (f": {s.purpose}" if s.purpose else "")]
            if s.questions:
                bits.append("ask: " + "; ".join(s.questions))
            if s.completion:
                bits.append(f"done when: {s.completion}")
            bits.append("may be skipped if not relevant" if s.skippable else "do not skip")
            stages.append(
                " (".join([bits[0], ", ".join(bits[1:])]) + ")" if len(bits) > 1 else bits[0]
            )
        section(
            "Conversation stages (a guide, not a script: answer questions and follow the caller)",
            stages,
        )
    if c.goals.qualification or c.goals.fields:
        lines = [f"Qualifies if: {q}" for q in c.goals.qualification]
        for f in c.goals.fields:
            kind = f"one of: {', '.join(f.choices)}" if f.type == "choice" and f.choices else f.type
            lines.append(
                f"Collect '{f.label}' ({kind}, {'required' if f.required else 'optional'})"
                + ("; read it back to confirm" if f.confirm else "")
            )
        lines.append(
            "Only ask for what is listed here. Never ask for passwords, OTPs, card or bank details."
        )
        section("Information to collect", lines)
    pol = c.policy
    section(
        "Topics",
        [
            "Stay on these topics: " + "; ".join(pol.allowed_topics) if pol.allowed_topics else "",
            "Do not discuss: " + "; ".join(pol.prohibited_topics) if pol.prohibited_topics else "",
            f"Boundaries: {ins.boundaries}" if ins.boundaries else "",
        ],
    )
    h = c.handoff
    triggers = [
        "the caller asks for a person" if h.on_request_for_human else "",
        f"you misunderstand the caller {pol.misunderstanding_threshold} times"
        if h.on_repeated_misunderstanding
        else "",
        "the caller raises a topic you must not discuss" if h.on_prohibited_topic else "",
    ]
    triggers = [t for t in triggers if t]
    if triggers:
        section(
            "Handing over to the team",
            [
                "If " + ", or ".join(triggers) + f', say: "{h.message}" and end the call politely.',
                "Never say you have transferred the call or booked anything: a person follows up later.",
            ],
        )
    section(
        "When the knowledge does not answer",
        [
            "Say you do not have that information"
            + (
                " and offer that the team will follow up."
                if c.knowledge.no_answer == "say_unknown_offer_followup"
                else "."
            )
        ],
    )
    if ins.advanced.strip():
        out.append("## Additional notes from the business\n" + ins.advanced.strip())
    return "\n\n".join(out)


def session_policy(c: AgentConfig) -> SessionPolicy:
    """Agent limits, clamped to Phase 8 platform caps (platform rules always win)."""
    return SessionPolicy(
        disclosure_text=c.identity.disclosure.strip(),
        max_duration_s=min(c.policy.max_duration_s, PLATFORM_MAX_DURATION_S),
        max_silence_prompts=c.policy.max_silence_prompts,
    )


# ------------------------------------------------------------------ validate


@dataclass
class Check:
    id: str
    section: str
    severity: Literal["blocked", "warning", "info"]
    message: str


@dataclass
class Report:
    checks: list[Check] = field(default_factory=list)

    def add(
        self, id_: str, section: str, severity: Literal["blocked", "warning", "info"], message: str
    ) -> None:
        self.checks.append(Check(id_, section, severity, message))

    @property
    def status(self) -> str:
        if any(c.severity == "blocked" for c in self.checks):
            return "blocked"
        if any(c.severity == "warning" for c in self.checks):
            return "warnings"
        return "passed"

    def as_dict(self) -> dict[str, Any]:
        return {"status": self.status, "checks": [c.__dict__ for c in self.checks]}


def validate(
    raw: dict[str, Any], *, visible_collection_ids: set[str], active_collection_ids: set[str]
) -> Report:
    r = Report()
    try:
        c = parse(raw)
    except (ValueError, ValidationError) as exc:
        msg = exc.errors()[0]["msg"] if isinstance(exc, ValidationError) else str(exc)
        loc = (
            ".".join(str(x) for x in exc.errors()[0]["loc"])
            if isinstance(exc, ValidationError)
            else "configuration"
        )
        r.add("schema", loc, "blocked", f"Invalid configuration: {msg}")
        return r

    i = c.identity
    if not i.agent_name.strip():
        r.add("identity.name", "identity", "blocked", "Give the agent a name callers will hear.")
    if not (i.objective.strip() or c.goals.primary.strip()):
        r.add("identity.objective", "identity", "blocked", "Describe the agent's objective.")
    if not i.business_name.strip():
        r.add(
            "identity.business",
            "identity",
            "warning",
            "No business name: the agent cannot say who it calls for.",
        )
    if not i.disclosure.strip():
        r.add(
            "identity.disclosure",
            "identity",
            "blocked",
            "An AI disclosure is required: it is spoken first on every call.",
        )
    elif not _AI_WORDS.search(i.disclosure):
        r.add(
            "identity.disclosure_ai",
            "identity",
            "blocked",
            "The disclosure must say the caller is speaking with an AI.",
        )
    else:
        try:
            session_policy(c).validate()
        except PolicyError as exc:
            r.add("policy.limits", "policy", "blocked", str(exc))

    texts = [i.role, i.organization_context, c.instructions.flow, c.instructions.boundaries,
             c.instructions.advanced, c.instructions.opening, c.instructions.fallback]  # fmt: skip
    joined = "\n".join(texts)
    if _CLAIMS_HUMAN.search(joined):
        r.add(
            "conflict.human",
            "instructions",
            "blocked",
            "Instructions ask the agent to claim it is human or hide that it is an AI. This is never allowed.",
        )
    if _OVERRIDE.search(joined):
        r.add(
            "conflict.override",
            "instructions",
            "warning",
            "Instructions try to override rules, consent or opt-out. Platform rules always win; remove this text.",
        )
    if c.instructions.advanced.strip():
        r.add(
            "instructions.advanced",
            "instructions",
            "info",
            "Advanced notes are added below the structured sections and cannot change platform rules.",
        )

    lang = c.language
    if lang.primary not in LANGUAGES or any(x not in LANGUAGES for x in lang.allowed):
        r.add(
            "language.unsupported",
            "language",
            "blocked",
            "Only English, Hindi and Hinglish are available.",
        )
    if lang.switching == "follow_caller" and lang.primary not in [*lang.allowed, "multi"]:
        r.add(
            "language.primary",
            "language",
            "warning",
            "The primary language is not in the allowed list.",
        )
    r.add("language.status", "language", "info", f"Languages are {LANGUAGE_STATUS}.")

    keys = [s.key for s in c.stages]
    if len(keys) != len(set(keys)):
        r.add("stages.duplicate", "stages", "blocked", "Two conversation stages have the same key.")
    fkeys = [f.key for f in c.goals.fields]
    if len(fkeys) != len(set(fkeys)):
        r.add("goals.duplicate", "goals", "blocked", "Two data fields have the same key.")
    for f in c.goals.fields:
        if _SENSITIVE.search(f.key) or _SENSITIVE.search(f.label):
            r.add(
                f"goals.sensitive.{f.key}",
                "goals",
                "blocked",
                f"'{f.label}' looks like sensitive data (card, bank, OTP, password or ID). Agents must not collect it.",
            )
        if f.type == "choice" and len(f.choices) < 2:
            r.add(
                f"goals.choices.{f.key}",
                "goals",
                "blocked",
                f"'{f.label}' needs at least two choices.",
            )
        if f.type != "choice" and f.choices:
            r.add(
                f"goals.choices_unused.{f.key}",
                "goals",
                "warning",
                f"'{f.label}' has choices but is not a choice field.",
            )

    for cid in c.knowledge.collection_ids:
        if cid not in visible_collection_ids:
            r.add(
                f"knowledge.access.{cid[:8]}",
                "knowledge",
                "blocked",
                "A knowledge collection is missing or not available to you.",
            )
        elif cid not in active_collection_ids:
            r.add(
                f"knowledge.archived.{cid[:8]}",
                "knowledge",
                "blocked",
                "A knowledge collection is archived.",
            )
    if not c.knowledge.collection_ids:
        r.add(
            "knowledge.none",
            "knowledge",
            "warning",
            "No knowledge collections: the agent can only use its instructions for facts.",
        )

    for t in c.tools:
        if t not in AVAILABLE_TOOLS:
            r.add(
                f"tools.unknown.{t[:20]}",
                "tools",
                "blocked",
                f"Tool '{t}' does not exist on this platform.",
            )

    overlap = {x.lower() for x in c.policy.allowed_topics} & {
        x.lower() for x in c.policy.prohibited_topics
    }
    if overlap:
        r.add(
            "policy.topics",
            "policy",
            "blocked",
            "A topic is both allowed and prohibited: " + ", ".join(sorted(overlap)),
        )
    return r


# ------------------------------------------------------------------ diff


def flatten(data: Any, prefix: str = "") -> dict[str, Any]:
    if isinstance(data, dict):
        out: dict[str, Any] = {}
        for k, v in data.items():
            out.update(flatten(v, f"{prefix}.{k}" if prefix else str(k)))
        return out
    return {prefix: data}


def diff(old: dict[str, Any] | None, new: dict[str, Any]) -> dict[str, Any]:
    a, b = flatten(old or {}), flatten(new)
    changed = sorted(k for k in a.keys() & b.keys() if a[k] != b[k])
    return {
        "changed": [{"field": k, "from": a[k], "to": b[k]} for k in changed][:200],
        "added": sorted(b.keys() - a.keys())[:200],
        "removed": sorted(a.keys() - b.keys())[:200],
        "count": len(changed) + len(b.keys() - a.keys()) + len(a.keys() - b.keys()),
    }
