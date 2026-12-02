"""Phase 8.1 — voice engine core: session state machine, adapter contract types,
policy layer and latency metrics (spec §5, §7-§11, §14, §17). Pure unit tests."""

from __future__ import annotations

import pytest

from app.services.voice import metrics as m
from app.services.voice.adapters.base import (
    TELEPHONY_MULAW_8K,
    AudioFormat,
    VoiceProviderError,
)
from app.services.voice.policy import (
    PolicyError,
    SessionPolicy,
    check_tool_call,
    clamp_response,
    detect_opt_out,
    termination_reason,
)
from app.services.voice.state_machine import (
    HISTORY_MAX,
    STATES,
    TERMINAL,
    TRANSITIONS,
    SessionStateMachine,
)

POLICY = SessionPolicy(disclosure_text="Hi, this is an AI assistant calling for Acme.")

# ------------------------------------------------------------------ state machine


def test_transition_table_is_complete_and_terminal_states_are_sinks() -> None:
    assert set(TRANSITIONS) == set(STATES)
    for state, targets in TRANSITIONS.items():
        assert targets <= set(STATES)
        if state in TERMINAL:
            assert targets == frozenset()
        else:  # every live state can be ended safely
            assert "failed" in targets and ("ending" in targets or state == "ending")


def test_happy_path_with_barge_in() -> None:
    sm = SessionStateMachine()
    path = [
        "initializing",
        "ready",
        "speaking",  # disclosure
        "listening",
        "transcribing",
        "processing",
        "speaking",
        "interrupted",  # caller talks over the AI
        "transcribing",
        "processing",
        "speaking",
        "listening",
    ]
    for i, s in enumerate(path, 1):
        r = sm.apply(s)  # type: ignore[arg-type]
        assert r.applied, (s, r.outcome)
        assert r.transition is not None and r.transition.seq == i
    sm.end("caller_hangup")
    assert sm.state == "completed" and sm.terminal
    assert [t.to_state for t in sm.history][-2:] == ["ending", "completed"]
    assert "speaking" in sm.first_entered


def test_invalid_duplicate_stale_and_terminal_events_are_not_applied() -> None:
    sm = SessionStateMachine()
    assert sm.apply("speaking").outcome == "invalid"  # created -> speaking not allowed
    assert sm.apply("initializing", seq=5).applied
    assert sm.apply("ready", seq=5).outcome == "duplicate"
    assert sm.apply("ready", seq=3).outcome == "stale"  # late event never overwrites
    assert sm.state == "initializing"
    assert sm.apply("ready", seq=6).applied
    sm.end("fatal", failed=True)
    assert sm.state == "failed"
    assert sm.apply("listening").outcome == "terminal"
    sm.end("again")  # idempotent
    assert sm.state == "failed" and sm.rejected == 2


def test_history_is_bounded() -> None:
    sm = SessionStateMachine()
    sm.apply("initializing")
    sm.apply("ready")
    sm.apply("listening")
    for _ in range(HISTORY_MAX):
        sm.apply("transcribing")
        sm.apply("listening")
    assert len(sm.history) == HISTORY_MAX


# ------------------------------------------------------------------ contracts


def test_audio_format_and_error_types() -> None:
    assert TELEPHONY_MULAW_8K.bytes_per_second == 8000
    assert AudioFormat("pcm16", 16000).bytes_per_second == 32000
    assert VoiceProviderError("stt", "timeout", "STT timed out").retryable
    assert not VoiceProviderError("llm", "auth_failed", "Bad key").retryable


# ------------------------------------------------------------------ policy


def test_policy_validation_enforces_platform_caps() -> None:
    assert POLICY.validate() is POLICY
    for bad in (
        {"disclosure_text": "  "},
        {"max_duration_s": 5},
        {"max_duration_s": 3 * 60 * 60},
        {"max_response_chars": 5000},
        {"max_tool_calls_per_turn": 9},
        {"silence_timeout_s": 0.5},
        {"end_on_opt_out": False},
    ):
        kw = {"disclosure_text": POLICY.disclosure_text, **bad}
        with pytest.raises(PolicyError):
            SessionPolicy(**kw).validate()  # type: ignore[arg-type]


def test_tool_calls_are_allowlisted_and_limited() -> None:
    p = SessionPolicy(disclosure_text="AI", allowed_tools=frozenset({"lookup_order"}))
    assert check_tool_call(p, "lookup_order", calls_this_turn=0, calls_this_session=0).allowed
    assert check_tool_call(p, "drop_table", calls_this_turn=0, calls_this_session=0).reason == (
        "tool_not_allowed"
    )
    assert check_tool_call(p, "lookup_order", calls_this_turn=2, calls_this_session=2).reason == (
        "tool_turn_limit"
    )
    assert check_tool_call(p, "lookup_order", calls_this_turn=0, calls_this_session=10).reason == (
        "tool_session_limit"
    )
    # No tools configured -> nothing runs, whatever the model asks.
    assert not check_tool_call(
        POLICY, "lookup_order", calls_this_turn=0, calls_this_session=0
    ).allowed


def test_long_replies_are_clamped_at_a_boundary() -> None:
    p = SessionPolicy(disclosure_text="AI", max_response_chars=60)
    short = "Sure, I can help."
    assert clamp_response(p, short) == (short, False)
    out, clamped = clamp_response(p, "word " * 30)
    assert clamped and out.endswith("word") and len(out) <= 60  # never splits a word
    text = (
        "Your order shipped yesterday. It should arrive by Friday evening, "
        "depending on the courier."
    )
    out, clamped = clamp_response(p, text)
    assert clamped and out == "Your order shipped yesterday." and len(out) <= 60
    hindi = "आपका ऑर्डर कल भेजा गया। यह शुक्रवार तक पहुँच जाना चाहिए, कूरियर पर निर्भर करता है और भी बहुत कुछ।"
    out, clamped = clamp_response(p, hindi)
    assert clamped and out.endswith("।") and len(out) <= 60


def test_termination_reasons() -> None:
    p = SessionPolicy(disclosure_text="AI", max_duration_s=60)
    ok = {"silence_prompts": 0, "consecutive_failures": 0}
    assert termination_reason(p, elapsed_s=10, **ok) is None
    assert termination_reason(p, elapsed_s=60, **ok) == "max_duration"
    assert (
        termination_reason(p, elapsed_s=10, silence_prompts=3, consecutive_failures=0) == "silence"
    )
    assert (
        termination_reason(p, elapsed_s=10, silence_prompts=0, consecutive_failures=2) == "failures"
    )


@pytest.mark.parametrize(
    "text",
    [
        "Please don't call me again.",
        "STOP CALLING ME!",
        "Remove my number from your list",
        "I want to opt out",
        "bhai call mat karo",
        "dobara phone mat karna",
        "mera number hata do",
        "मुझे कॉल मत करो",
        "कृपया दोबारा फ़ोन मत कीजिए।",
        "मेरा नंबर हटा दो",
    ],
)
def test_opt_out_phrases_are_detected(text: str) -> None:
    assert detect_opt_out(text)


@pytest.mark.parametrize(
    "text",
    [
        "Can you call me tomorrow instead?",
        "Yes please call me back at five",
        "कल कॉल करना",
        "haan call karo shaam ko",
        "I don't know my order number",
    ],
)
def test_ordinary_speech_is_not_opt_out(text: str) -> None:
    assert not detect_opt_out(text)


# ------------------------------------------------------------------ metrics


def test_percentiles_need_real_samples() -> None:
    assert m.percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 50) == 5
    assert m.percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 90) == 9
    assert m.percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 95) == 10
    few = m.summarise([120.0, 80.0])
    assert few.count == 2 and few.p50 is None and few.max == 120.0  # no fake percentiles
    enough = m.summarise([float(x) for x in range(100, 600, 100)])
    assert (enough.p50, enough.p95) == (300.0, 500.0)
    assert m.summarise([]).max is None


def test_session_metrics_collect_measured_values_only() -> None:
    s = m.SessionMetrics()
    assert s.observe_ms(m.LLM_FIRST_TOKEN_MS, 10.0, 10.25) == 250.0
    assert s.observe_ms(m.RESPONSE_MS, 5.0, 4.0) == 0.0  # clock skew never goes negative
    with pytest.raises(KeyError):
        s.observe_ms("made_up_metric", 0, 1)
    s.incr("audio_in_frames", 50)
    assert s.counters == {"audio_in_frames": 50}
    assert s.summary()[m.LLM_FIRST_TOKEN_MS]["count"] == 1
    for _ in range(m.MAX_SAMPLES_PER_KEY + 10):
        s.observe_ms(m.EGRESS_MS, 0, 0.001)
    assert s.summary()[m.EGRESS_MS]["count"] == m.MAX_SAMPLES_PER_KEY
