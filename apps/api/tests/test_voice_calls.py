"""Phase 8.7 — AI test calls end to end on PostgreSQL (spec §5, §14, §16, §20, §21):
engine readiness, Phase 6 policy gates (consent, permission, capability), the
`<Connect><Stream>` TwiML sent to the provider, the real WebSocket endpoint running the
pipeline with fake STT/LLM/TTS, opt-out -> lead do-not-contact, redacted transcript
persistence, and a blocked follow-up call."""

from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session
from starlette.websockets import WebSocketDisconnect

from app.api.v1.endpoints import voice as voice_ep
from app.services.voice.adapters.base import TELEPHONY_MULAW_8K, SttConfig, TtsConfig
from app.services.voice.context import CallContext
from app.services.voice.pipeline import LINES, PipelineConfig, VoicePipeline
from tests.auth_helpers import csrf
from tests.test_dialer import lead
from tests.test_telephony import SID, connected_provider, from_number
from tests.test_telephony import tel as _tel_fixture
from tests.test_voice_pipeline import FakeLlm, FakeStt, FakeTts

tel = _tel_fixture
CUSTOMER = "+14155550123"


@pytest.fixture
def keys(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings

    for k in ("DEEPGRAM_API_KEY", "ANTHROPIC_API_KEY", "ELEVENLABS_API_KEY"):
        monkeypatch.setenv(k, f"test-{k.lower()}")
    get_settings.cache_clear()


def v(t: str, path: str) -> str:
    return f"/api/v1/tenants/{t}/voice{path}"


def body(p: dict[str, Any], num: str, **kw: Any) -> dict[str, Any]:
    return {
        "provider_id": p["id"],
        "from_number_id": num,
        "idempotency_key": uuid.uuid4().hex,
        "voice_id": "VoiceAbc123",
        "language": "multi",
        "instructions": "You are calling on behalf of Tel Co about a water purifier order.",
        "disclosure_text": "Namaste, main Tel Co ki AI assistant hoon.",
        "persist_transcripts": True,
        **kw,
    }


class Fakes:
    """Pipeline factory with fake providers; exposes the live STT session thread-safely."""

    def __init__(self) -> None:
        self.stt = FakeStt()
        self.tts = FakeTts()
        self.llm = FakeLlm([["Ji, boliye."]])
        self.loop: asyncio.AbstractEventLoop | None = None
        self.pipeline: VoicePipeline | None = None

    def factory(
        self,
        *,
        runtime: Any,
        policy: Any,
        sm: Any,
        metrics: Any,
        on_opt_out: Any = None,
        retrieve: Any = None,
        on_handoff: Any = None,
    ) -> VoicePipeline:
        self.loop = asyncio.get_running_loop()
        self.pipeline = VoicePipeline(
            stt=self.stt,
            llm=self.llm,
            tts=self.tts,
            config=PipelineConfig(
                stt=SttConfig(language=runtime.language, audio=TELEPHONY_MULAW_8K),
                tts=TtsConfig(
                    voice_id=runtime.voice_id, language=runtime.language, output=TELEPHONY_MULAW_8K
                ),
                policy=policy,
                tenant_instructions=runtime.instructions,
                call_context=CallContext(),
            ),
            sm=sm,
            metrics=metrics,
            on_opt_out=on_opt_out,
            on_handoff=on_handoff,
        )
        return self.pipeline

    def say(self, words: str, lang: str = "hi") -> None:
        assert self.loop is not None
        self.loop.call_soon_threadsafe(self.stt.session.say, words, lang)


def run_stream(
    client: Any, token: str, call_sid: str, session_id: str, fakes: Fakes, caller_line: str
) -> list[dict[str, Any]]:
    """Drive the provider side: start, echo every mark (= audio played), speak once."""
    received: list[dict[str, Any]] = []
    spoke = False
    seq = 1
    with client.websocket_connect(f"/api/v1/voice/stream/{token}") as ws:
        ws.send_text(json.dumps({"event": "connected", "protocol": "Call"}))
        ws.send_text(
            json.dumps(
                {
                    "event": "start",
                    "sequenceNumber": "1",
                    "start": {
                        "streamSid": "MZ" + "1" * 32,
                        "callSid": call_sid,
                        "accountSid": SID,
                        "tracks": ["inbound"],
                        "mediaFormat": {
                            "encoding": "audio/x-mulaw",
                            "sampleRate": 8000,
                            "channels": 1,
                        },
                        "customParameters": {"session_id": session_id},
                    },
                }
            )
        )
        deadline = time.monotonic() + 10
        try:
            while time.monotonic() < deadline:
                msg = json.loads(ws.receive_text())
                received.append(msg)
                if msg["event"] == "mark":
                    seq += 1
                    ws.send_text(
                        json.dumps(
                            {"event": "mark", "sequenceNumber": str(seq), "mark": msg["mark"]}
                        )
                    )
                    if msg["mark"]["name"].endswith("-end") and not spoke:
                        spoke = True  # disclosure fully played: the caller answers
                        fakes.say(caller_line)
        except WebSocketDisconnect:
            pass
    return received


@pytest.mark.db
def test_engine_not_ready_without_keys(tel: dict[str, Any]) -> None:
    t, o = tel["t"], tel["owner"]
    status = o.get(v(t, "/engine")).json()
    assert status["ready"] is False
    assert "DEEPGRAM_API_KEY is not set" in status["components"]["stt"]["reason"]
    assert status["components"]["llm"]["model"] == "claude-opus-5-5"
    p = connected_provider(o, t)
    res = o.post(v(t, "/test-calls"), json=body(p, from_number(o, t), to=CUSTOMER), headers=csrf(o))
    assert res.status_code == 503 and res.json()["error"]["code"] == "engine_unavailable"


@pytest.mark.db
def test_ai_test_call_end_to_end_with_opt_out(
    tel: dict[str, Any], keys: None, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    t, o, m, fake = tel["t"], tel["owner"], tel["manager"], tel["fake"]
    p = connected_provider(o, t)
    num = from_number(o, t)
    assert o.get(v(t, "/engine")).json()["ready"] is True

    # Policy gates still apply: no consent -> no call, and no session is created.
    no_consent = lead(o, t, "+14155550177", consent=False)
    res = o.post(v(t, "/test-calls"), json=body(p, num, lead_id=no_consent["id"]), headers=csrf(o))
    assert res.json()["error"]["code"] == "contact_not_eligible"
    assert db_session.execute(text("SELECT count(*) FROM voice_sessions")).scalar() == 0
    # Managers may not run AI test calls (voice.config.manage).
    assert (
        m.post(v(t, "/test-calls"), json=body(p, num, to=CUSTOMER), headers=csrf(m)).status_code
        == 403
    )
    bad = o.post(
        v(t, "/test-calls"), json=body(p, num, to=CUSTOMER, voice_id="../x"), headers=csrf(o)
    )
    assert bad.json()["error"]["code"] == "invalid_voice_config"

    person = lead(o, t, CUSTOMER, consent=True)
    res = o.post(v(t, "/test-calls"), json=body(p, num, lead_id=person["id"]), headers=csrf(o))
    assert res.status_code == 201, res.text
    out = res.json()
    call, session_id = out["call"], out["session_id"]
    assert call["channel"] == "ai_voice" and session_id
    twiml = fake.last_create["Twiml"][0]
    assert twiml.startswith("<Response><Connect><Stream url=")
    found = re.search(r"/api/v1/voice/stream/([A-Za-z0-9_-]+)", twiml)
    assert found is not None
    token = found.group(1)
    assert f'value="{session_id}"' in twiml
    row = db_session.execute(
        text("SELECT runtime_config, stream_token_hash, policy FROM voice_sessions WHERE id = :i"),
        {"i": session_id},
    ).one()
    assert row[0]["voice_id"] == "VoiceAbc123" and row[0]["llm_model"] == "claude-opus-5-5"
    assert token not in json.dumps(row[0]) and row[1] != token  # only the hash is stored
    assert row[2]["persist_transcripts"] is True

    fakes = Fakes()
    monkeypatch.setattr(voice_ep, "PIPELINE_FACTORY", fakes.factory)
    received = run_stream(
        tel["hook"],
        token,
        call["provider_call_id"],
        session_id,
        fakes,
        "mera number 98765 43210 hai, mujhe dobara call mat karna",
    )
    assert fakes.tts.spoken[0] == "Namaste, main Tel Co ki AI assistant hoon."
    assert fakes.tts.spoken[-1] == LINES["opt_out"]["hi"]
    assert fakes.llm.requests == []  # opt-out never reaches the model
    assert any(msg["event"] == "media" for msg in received)

    s = db_session.execute(
        text("SELECT state, termination_reason, counters FROM voice_sessions WHERE id = :i"),
        {"i": session_id},
    ).one()
    assert s[0] == "completed" and s[1] == "opt_out" and s[2]["opt_out"] == 1
    dnc = db_session.execute(
        text("SELECT do_not_contact, contact_eligibility, dnc_reason FROM leads WHERE id = :i"),
        {"i": person["id"]},
    ).one()
    assert dnc[0] is True and dnc[1] != "eligible" and "AI call" in dnc[2]
    turns = db_session.execute(
        text(
            "SELECT speaker, text_redacted, redaction_metadata FROM voice_turns "
            "WHERE session_id = :i ORDER BY seq"
        ),
        {"i": session_id},
    ).all()
    assert [r[0] for r in turns] == ["ai", "caller", "ai"]
    assert "98765" not in turns[1][1] and "[number]" in turns[1][1]
    assert turns[1][2] == {"numbers_masked": 1}
    events = {
        r[0]
        for r in db_session.execute(
            text("SELECT event_type FROM voice_session_events WHERE session_id = :i"),
            {"i": session_id},
        )
    }
    assert {"session.created", "stream.started", "policy.opt_out", "session.ended"} <= events
    audit = {r[0] for r in db_session.execute(text("SELECT event_type FROM tenant_audit_events"))}
    assert {"voice.test_call.requested", "voice.opt_out"} <= audit

    # The lead is now do-not-contact: the next AI call is blocked by Phase 6.
    again = o.post(v(t, "/test-calls"), json=body(p, num, lead_id=person["id"]), headers=csrf(o))
    assert again.json()["error"]["code"] in ("contact_not_eligible", "dnc_suppressed")


@pytest.mark.db
def test_provider_without_media_streams_cannot_place_ai_calls(
    tel: dict[str, Any], keys: None, db_session: Session
) -> None:
    t, o = tel["t"], tel["owner"]
    p = connected_provider(o, t)
    db_session.execute(
        text(
            "UPDATE telephony_providers SET capabilities = capabilities - 'media_streams' "
            "WHERE id = :i"
        ),
        {"i": p["id"]},
    )
    db_session.commit()
    res = o.post(v(t, "/test-calls"), json=body(p, from_number(o, t), to=CUSTOMER), headers=csrf(o))
    assert res.json()["error"]["code"] == "capability_unsupported"
