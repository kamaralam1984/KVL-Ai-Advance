"""Conversation state (Phase 8.4, spec §9), ADR-801.

Holds what was *actually said*: caller turns are final transcripts; an AI turn that
was interrupted keeps only the part the caller heard (confirmed by transport marks),
so the model's memory matches the call. History sent to the LLM is pruned oldest-first
to a token budget and is bounded in memory.

Transcript text lives only in memory for the session unless the policy persists it.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Final, Literal

from app.services.voice.adapters.base import LlmMessage

MAX_TURNS_IN_MEMORY: Final = 200


def estimate_tokens(text: str) -> int:
    """Conservative estimate (~3 chars/token, which also covers Devanagari). Used only
    for budgeting; the provider's reported usage is the measurement."""
    return max(1, (len(text) + 2) // 3)


@dataclass(frozen=True)
class Turn:
    speaker: Literal["caller", "ai"]
    text: str
    interrupted: bool = False


@dataclass
class Conversation:
    turns: deque[Turn] = field(default_factory=lambda: deque(maxlen=MAX_TURNS_IN_MEMORY))
    pruned: int = 0  # turns dropped from LLM context by the budget (for diagnostics)

    def add_caller(self, text: str) -> None:
        text = text.strip()
        if text:
            self.turns.append(Turn("caller", text))

    def add_ai(self, generated: str, *, spoken: str | None = None) -> None:
        """`spoken` is the confirmed-played prefix when the turn was interrupted."""
        if spoken is None:
            text, interrupted = generated.strip(), False
        else:
            text, interrupted = spoken.strip(), True
        if text:
            self.turns.append(Turn("ai", text, interrupted))

    def llm_messages(self, token_budget: int) -> tuple[LlmMessage, ...]:
        """Newest turns that fit the budget, merged into alternating roles, starting
        with the caller (Messages API requirement)."""
        picked: list[Turn] = []
        used = 0
        for turn in reversed(self.turns):
            cost = estimate_tokens(turn.text)
            if used + cost > token_budget:
                break
            picked.append(turn)
            used += cost
        self.pruned = len(self.turns) - len(picked)
        picked.reverse()
        while picked and picked[0].speaker != "caller":
            picked.pop(0)
        merged: list[LlmMessage] = []
        for turn in picked:
            role: Literal["user", "assistant"] = "user" if turn.speaker == "caller" else "assistant"
            text = turn.text + (" [interrupted by caller]" if turn.interrupted else "")
            if merged and merged[-1].role == role:
                merged[-1] = LlmMessage(role, f"{merged[-1].text}\n{text}")
            else:
                merged.append(LlmMessage(role, text))
        return tuple(merged)
