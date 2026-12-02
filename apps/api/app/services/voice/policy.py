"""Session policy & safety layer (Phase 8 spec §14).

Deterministic, server-side and outside the model: the LLM can neither read nor change
these values. Every decision returns a reason code that is logged/audited (never the
transcript text).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Final

# Platform caps: tenant configuration may tighten these, never loosen them.
PLATFORM_MAX_DURATION_S: Final = 30 * 60
PLATFORM_MAX_RESPONSE_CHARS: Final = 1200
PLATFORM_MAX_TOOL_CALLS_PER_TURN: Final = 3
PLATFORM_MAX_TOOL_CALLS_PER_SESSION: Final = 20


class PolicyError(ValueError):
    """Invalid policy configuration (rejected before a session can start)."""


@dataclass(frozen=True)
class SessionPolicy:
    # Spoken at the start of every AI call (spec §2, §13: transparent AI identity).
    disclosure_text: str
    max_duration_s: int = 10 * 60
    max_response_chars: int = 500  # voice replies stay short by default
    max_tool_calls_per_turn: int = 2
    max_tool_calls_per_session: int = 10
    allowed_tools: frozenset[str] = field(default_factory=frozenset)
    silence_timeout_s: float = 8.0  # caller silent this long -> one re-prompt
    max_silence_prompts: int = 2  # then end politely
    max_consecutive_failures: int = 2  # STT/LLM/TTS failures in a row -> end
    persist_transcripts: bool = False  # off by default (spec §16)
    end_on_opt_out: bool = True  # cannot be disabled: see validate()

    def validate(self) -> SessionPolicy:
        if not self.disclosure_text.strip():
            raise PolicyError("An AI disclosure message is required.")
        if not 30 <= self.max_duration_s <= PLATFORM_MAX_DURATION_S:
            raise PolicyError(f"Call length must be 30 s to {PLATFORM_MAX_DURATION_S // 60} min.")
        if not 40 <= self.max_response_chars <= PLATFORM_MAX_RESPONSE_CHARS:
            raise PolicyError(f"Replies must allow 40 to {PLATFORM_MAX_RESPONSE_CHARS} characters.")
        if not 0 <= self.max_tool_calls_per_turn <= PLATFORM_MAX_TOOL_CALLS_PER_TURN:
            raise PolicyError("Too many tool calls per turn.")
        if not 0 <= self.max_tool_calls_per_session <= PLATFORM_MAX_TOOL_CALLS_PER_SESSION:
            raise PolicyError("Too many tool calls per call.")
        if not 2.0 <= self.silence_timeout_s <= 30.0:
            raise PolicyError("Silence timeout must be 2 to 30 seconds.")
        if not 0 <= self.max_silence_prompts <= 5:
            raise PolicyError("Silence re-prompts must be 0 to 5.")
        if not 1 <= self.max_consecutive_failures <= 5:
            raise PolicyError("Consecutive failures before ending must be 1 to 5.")
        if not self.end_on_opt_out:
            raise PolicyError("Opt-out requests always end the call.")
        return self


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str  # stable code, e.g. "ok", "tool_not_allowed"


ALLOW: Final = Decision(True, "ok")


def check_tool_call(
    policy: SessionPolicy, name: str, *, calls_this_turn: int, calls_this_session: int
) -> Decision:
    """Model-requested tool calls are validated here before anything runs."""
    if name not in policy.allowed_tools:
        return Decision(False, "tool_not_allowed")
    if calls_this_turn >= policy.max_tool_calls_per_turn:
        return Decision(False, "tool_turn_limit")
    if calls_this_session >= policy.max_tool_calls_per_session:
        return Decision(False, "tool_session_limit")
    return ALLOW


def clamp_response(policy: SessionPolicy, text: str) -> tuple[str, bool]:
    """Shorten an over-long reply without cutting a word: prefer the last sentence end
    inside the limit, then the last phrase break, then the last space.
    Returns (text, was_clamped)."""
    limit = policy.max_response_chars
    if len(text) <= limit:
        return text, False
    # Look one character past the limit so a sentence ending exactly at it still counts.
    window = text[: limit + 1]
    sentence = max(window.rfind(p) for p in (". ", "? ", "! ", "। "))
    if sentence > 0:
        return window[: sentence + 1].rstrip(), True
    phrase = window.rfind(", ")
    if phrase > 0:
        return window[:phrase].rstrip(), True
    space = window.rfind(" ")
    return (window[:space] if space > 0 else text[:limit]).rstrip(), True


TerminationReason = str  # "max_duration", "silence", "opt_out", "failures", ...


def termination_reason(
    policy: SessionPolicy,
    *,
    elapsed_s: float,
    silence_prompts: int,
    consecutive_failures: int,
) -> TerminationReason | None:
    if elapsed_s >= policy.max_duration_s:
        return "max_duration"
    if silence_prompts > policy.max_silence_prompts:
        return "silence"
    if consecutive_failures >= policy.max_consecutive_failures:
        return "failures"
    return None


# ------------------------------------------------------------------ opt-out

# A caller saying "don't call me" ends the AI call and is flagged for the CRM
# do-not-contact flow. Phrases cover English, Hindi (Devanagari) and romanised
# Hinglish. This is a deterministic floor, not a classifier: it errs on ending the
# call. Extend the list only with tested phrases.
_OPT_OUT_PATTERNS: Final = tuple(
    re.compile(p)
    for p in (
        r"\b(do not|don't|dont|never|stop) (call|calling|ring|phone)( me| us)?\b",
        r"\bremove (me|my number)\b",
        r"\b(unsubscribe|opt me out|opt out)\b",
        r"\bput me on (the )?(dnc|do not call)\b",
        r"\b(call|phone|fone) (mat|mt|naa?|nahi|nahin) (karo|karna|kare|karein|kijiye|kariye)\b",
        r"\b(mat|naa?|nahi|nahin) (karo|karna|kijiye) (call|phone)\b",
        r"\bdobara (call|phone) (mat|naa?|nahi)\b",
        r"\b(mera|hamara) (number|naam) (hata|hatao|hata do|remove)",
        r"(कॉल|फोन|फ़ोन) (मत|ना|न|नहीं) (करो|करना|करें|कीजिए|करिए)",
        r"(मत|नहीं) (करो|करना) (कॉल|फोन|फ़ोन)",
        r"(मेरा|हमारा) (नंबर|नाम) (हटा|हटाओ|हटा दो|हटाइए)",
        r"दोबारा (कॉल|फोन|फ़ोन) (मत|ना|नहीं)",
    )
)


def _normalise(text: str) -> str:
    # Replace punctuation/symbols by category, not with [^\w]: Devanagari vowel signs
    # are combining marks (Mn/Mc) that \w does not match, and must stay in the word.
    text = unicodedata.normalize("NFC", text).casefold().replace("\u2019", "'")
    text = "".join(" " if unicodedata.category(c)[0] in "PSZ" and c != "'" else c for c in text)
    return re.sub(r"\s+", " ", text).strip()


def detect_opt_out(final_transcript: str) -> bool:
    """Run on *final* transcripts only (partials change)."""
    t = _normalise(final_transcript)
    return any(p.search(t) for p in _OPT_OUT_PATTERNS)


# ------------------------------------------------------------------ handoff (Phase 10)

# Caller explicitly asks for a person. Deterministic floor like opt-out; tested phrases
# only (English, Hindi, romanised Hinglish).
_HUMAN_PATTERNS: Final = tuple(
    re.compile(p)
    for p in (
        r"\b(talk|speak|connect me|transfer me|put me through)\b.{0,20}\b(to|with)\b.{0,15}"
        r"\b(a |an |the |your )?(human|person|real person|agent|representative|manager|someone)\b",
        r"\b(i want|i need|can i get|give me)\b.{0,15}"
        r"\b(a |an |the )?(human|real person|representative|manager)\b",
        r"\b(are you a|is this a) (bot|robot|machine)\b.{0,30}\b(human|person)\b",
        r"\b(insaan|insan|aadmi|kisi|manager|agent|banda)\b.{0,15}"
        r"\b(se )?baat (karao|karwao|karna hai|karni hai|karwa do|kara do)\b",
        r"(इंसान|आदमी|किसी|मैनेजर|एजेंट).{0,15}(से )?बात (कराओ|करवाओ|करनी है|करना है|करवा दो|करा दो)",
    )
)


def detect_human_request(final_transcript: str) -> bool:
    t = _normalise(final_transcript)
    return any(p.search(t) for p in _HUMAN_PATTERNS)
