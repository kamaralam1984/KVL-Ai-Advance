"""Phase 8.4 — turn detection, endpointing, barge-in confirmation, silence and
conversation state (spec §8, §9, §12). Pure, clock-driven unit tests."""

from __future__ import annotations

import pytest

from app.services.voice.adapters.base import SttEvent
from app.services.voice.conversation import Conversation, estimate_tokens
from app.services.voice.turn_detector import (
    BargeIn,
    Silence,
    TurnComplete,
    TurnConfig,
    TurnDetector,
    sounds_unfinished,
)

SEQ = iter(range(1, 10_000))


def ev(kind: str, at: float, text: str = "", lang: str | None = None) -> SttEvent:
    return SttEvent(kind=kind, seq=next(SEQ), at_monotonic=at, text=text, language=lang)  # type: ignore[arg-type]


def feed(td: TurnDetector, *events: SttEvent) -> list[object]:
    out: list[object] = []
    for e in events:
        out.extend(td.on_event(e, e.at_monotonic))
    return out


@pytest.mark.parametrize(
    ("text", "unfinished"),
    [
        ("I want to know about my order and", True),
        ("mujhe ek cheez puchni thi lekin", True),
        ("मैं यह जानना चाहता था कि", True),
        ("the price is,", True),
        ("so...", True),
        ("Mera naam Kamar hai", False),  # complete Hindi sentence ends in "hai"
        ("What time is it", False),
        ("Is it shipped?", False),
        ("haan theek hai", False),
        ("", False),
    ],
)
def test_unfinished_phrases(text: str, unfinished: bool) -> None:
    assert sounds_unfinished(text) is unfinished


def test_turn_completes_on_provider_end_of_speech() -> None:
    td = TurnDetector()
    out = feed(
        td,
        ev("speech_started", 1.0),
        ev("partial", 1.4, "where is"),
        ev("final", 2.0, "Where is my order?", "en"),
        ev("speech_ended", 2.2),
    )
    assert len(out) == 1 and isinstance(out[0], TurnComplete)
    turn = out[0]
    assert turn.text == "Where is my order?" and turn.language == "en"
    assert turn.speech_started_at == 1.0 and turn.endpointing_ms == 0.0
    assert td.tick(9.0) == []  # nothing left over


def test_unfinished_phrase_waits_for_grace_and_resumed_speech_joins_the_turn() -> None:
    td = TurnDetector(TurnConfig(grace_ms=700))
    out = feed(td, ev("speech_started", 0.0), ev("final", 1.0, "mujhe order chahiye aur"))
    out += feed(td, ev("speech_ended", 1.1))
    assert out == []  # "aur" -> wait
    assert td.tick(1.5) == []
    # Caller continues within the grace window: same turn.
    out = feed(td, ev("speech_started", 1.6), ev("final", 2.4, "uska status bhi"))
    out += feed(td, ev("speech_ended", 2.5))
    assert len(out) == 1 and isinstance(out[0], TurnComplete)
    assert out[0].text == "mujhe order chahiye aur uska status bhi"


def test_resumed_turn_completes_with_all_finals() -> None:
    td = TurnDetector(TurnConfig(grace_ms=700))
    feed(td, ev("speech_started", 0.0), ev("final", 1.0, "mujhe order chahiye aur"))
    feed(td, ev("speech_ended", 1.1))
    out = feed(td, ev("speech_started", 1.6), ev("final", 2.4, "uska status batao"))
    out += feed(td, ev("speech_ended", 2.5))
    assert len(out) == 1 and isinstance(out[0], TurnComplete)
    assert out[0].text == "mujhe order chahiye aur uska status batao"
    assert out[0].speech_started_at == 0.0


def test_grace_expires_into_a_completed_turn() -> None:
    td = TurnDetector(TurnConfig(grace_ms=700))
    feed(td, ev("speech_started", 0.0), ev("final", 1.0, "I was calling because"))
    feed(td, ev("speech_ended", 1.0))
    assert td.tick(1.6) == []
    out = td.tick(1.75)
    assert len(out) == 1 and isinstance(out[0], TurnComplete)
    assert out[0].endpointing_ms == 750.0


def test_missing_provider_endpoint_falls_back_after_max_wait() -> None:
    td = TurnDetector(TurnConfig(max_final_wait_ms=1500))
    feed(td, ev("speech_started", 0.0), ev("final", 1.0, "yes please"))
    feed(td, ev("speech_ended", 1.0))  # completes immediately
    td2 = TurnDetector(TurnConfig(max_final_wait_ms=1500))
    feed(td2, ev("speech_started", 0.0), ev("final", 1.0, "yes please"))
    td2._in_speech = False  # provider never sent end-of-speech
    assert td2.tick(2.4) == []
    out = td2.tick(2.5)
    assert len(out) == 1 and isinstance(out[0], TurnComplete) and out[0].text == "yes please"


def test_barge_in_needs_real_words_not_noise() -> None:
    td = TurnDetector(TurnConfig(min_barge_in_chars=4))
    td.ai_started(0.0)
    assert feed(td, ev("speech_started", 1.0)) == []  # VAD alone: maybe a cough
    assert feed(td, ev("partial", 1.2, "uh")) == []  # too short
    out = feed(td, ev("partial", 1.4, "wait wait"))
    assert len(out) == 1 and isinstance(out[0], BargeIn)
    assert out[0].text == "wait wait" and out[0].speech_started_at == 1.0
    assert feed(td, ev("partial", 1.6, "wait wait I have")) == []  # only once per turn
    td.ai_finished(1.7)
    out = feed(td, ev("final", 2.0, "wait wait I have a question"), ev("speech_ended", 2.1))
    assert [type(a) for a in out] == [TurnComplete]


def test_rapid_repeated_interruptions_each_fire_once() -> None:
    td = TurnDetector()
    fired = 0
    t = 0.0
    for _ in range(5):
        td.ai_started(t)
        out = feed(td, ev("speech_started", t + 0.1), ev("partial", t + 0.2, "no no no"))
        fired += sum(isinstance(a, BargeIn) for a in out)
        td.ai_finished(t + 0.3)
        out = feed(td, ev("final", t + 0.4, "no no no"), ev("speech_ended", t + 0.5))
        assert [type(a) for a in out] == [TurnComplete]
        t += 1.0
    assert fired == 5


def test_silence_after_ai_finishes_repeats_per_timeout() -> None:
    td = TurnDetector(TurnConfig(silence_timeout_s=8.0))
    td.ai_started(0.0)
    assert td.tick(20.0) == []  # never "silent" while the AI is talking
    td.ai_finished(10.0)
    assert td.tick(17.9) == []
    out = td.tick(18.0)
    assert out == [Silence(8.0)]
    assert td.tick(25.0) == [] and td.tick(26.0) == [Silence(8.0)]
    feed(td, ev("speech_started", 27.0))
    assert td.tick(40.0) == []  # caller speaking -> no silence


# ------------------------------------------------------------------ conversation


def test_conversation_keeps_only_what_the_caller_heard() -> None:
    c = Conversation()
    c.add_caller("Mera order kab aayega?")
    c.add_ai(
        "Aapka order kal shaam tak pahunch jayega. Kya main aur kuch madad kar sakti hoon?",
        spoken="Aapka order kal shaam tak",
    )
    c.add_caller("Thik hai, shukriya")
    msgs = c.llm_messages(token_budget=1000)
    assert [m.role for m in msgs] == ["user", "assistant", "user"]
    assert msgs[1].text == "Aapka order kal shaam tak [interrupted by caller]"


def test_history_budget_prunes_oldest_and_starts_with_caller() -> None:
    c = Conversation()
    for i in range(10):
        c.add_caller(f"question number {i} " + "x" * 30)
        c.add_ai(f"answer number {i} " + "y" * 30)
    budget = estimate_tokens(c.turns[-1].text) * 3
    msgs = c.llm_messages(token_budget=budget)
    assert msgs[0].role == "user" and msgs[-1].role == "assistant"
    assert "question number 9" in msgs[0].text and c.pruned >= 17
    assert sum(estimate_tokens(m.text) for m in msgs) <= budget
    # Consecutive same-speaker turns merge (the API needs alternating roles).
    c2 = Conversation()
    c2.add_caller("hello")
    c2.add_caller("are you there?")
    c2.add_ai("")  # empty AI turn is not recorded
    assert c2.llm_messages(100) == (msgs[0].__class__("user", "hello\nare you there?"),)
