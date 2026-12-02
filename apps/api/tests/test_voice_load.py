"""Phase 8.9 — concurrency, isolation and engine-overhead baseline (spec §17, §25).

Runs many full voice sessions (real bridge + pipeline + turn detector + chunker) at
once in one event loop, with fake providers that add fixed, known delays. Because the
provider delays are known, what remains of the measured response time is the engine's
own overhead. This is a baseline for the engine, not a claim about provider latency
(real providers are measured on live calls; see the Phase 8 report).

Also checks: no cross-talk between sessions, every session ends cleanly, no tasks leak.
"""

from __future__ import annotations

import asyncio
import os
import statistics
import time
from typing import Any

import pytest

from app.services.voice.metrics import percentile
from tests.test_voice_pipeline import Call, FakeLlm, FakeTts, until

pytestmark = pytest.mark.anyio
SESSIONS = int(os.environ.get("KVL_VOICE_LOAD_SESSIONS", "25"))
LLM_DELAY = 0.04  # per text delta
TTS_DELAY = 0.02  # per audio chunk


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def one_session(i: int) -> dict[str, Any]:
    reply = [f"Session {i} answer part {k}. " for k in range(3)]
    call = Call(llm=FakeLlm([reply], delay=LLM_DELAY), tts=FakeTts(delay=TTS_DELAY))
    await call.start()
    await until(lambda: call.sm.state == "listening", timeout=20)
    call.stt.session.say(f"question from caller {i}", "en")
    await until(lambda: len(call.tts.streams) == 2 and call.sm.state == "listening", timeout=20)
    result = await call.stop()
    return {
        "i": i,
        "reason": result.reason,
        "spoken": call.tts.spoken[1],
        "request": call.llm.requests[0].messages[-1].text,
        "response_ms": list(call.metrics.samples["response_ms"]),
        "first_token_ms": list(call.metrics.samples["llm_first_token_ms"]),
    }


async def test_concurrent_sessions_are_isolated_and_overhead_is_measured() -> None:
    before = len(asyncio.all_tasks())
    started = time.monotonic()
    results = await asyncio.gather(*(one_session(i) for i in range(SESSIONS)))
    wall = time.monotonic() - started

    for r in results:  # isolation: every session heard and said only its own words
        assert r["reason"] == "stream_stopped"
        assert r["request"] == f"question from caller {r['i']}"
        assert r["spoken"] == " ".join(f"Session {r['i']} answer part {k}." for k in range(3))

    # Response = turn complete -> first AI audio handed to the transport. The known
    # provider time inside it is one LLM delta + one TTS chunk.
    floor_ms = (LLM_DELAY + TTS_DELAY) * 1000
    overhead = sorted(max(0.0, x - floor_ms) for r in results for x in r["response_ms"])
    p50, p95 = percentile(overhead, 50), percentile(overhead, 95)
    print(
        f"\n[voice load] sessions={SESSIONS} wall={wall:.2f}s "
        f"engine_overhead_ms p50={p50:.1f} p95={p95:.1f} max={overhead[-1]:.1f} "
        f"(provider floor {floor_ms:.0f} ms excluded)"
    )
    # Generous bound so CI noise does not flap; the printed numbers are the record.
    assert p95 < 500, f"engine overhead p95 {p95:.0f} ms"
    assert statistics.mean(overhead) < 300

    await asyncio.sleep(0.1)
    leaked = [t for t in asyncio.all_tasks() if not t.done()]
    assert len(leaked) <= before, f"{len(leaked) - before} task(s) leaked"
