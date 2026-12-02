"""Phase 8.2 — media-stream endpoint with PostgreSQL (spec §6, §16, §20): session
issue, single-use/expiring stream tokens, call + account binding, lifecycle
persistence (state, reason, counters, redacted events), and tenant isolation (RLS as
`kvl_app`). Twilio is emulated; the WebSocket is driven in-process."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.db.models_telephony import TelephonyCall
from app.db.models_voice import VoiceSession, VoiceSessionEvent
from app.services.voice import sessions as vs
from app.services.voice.policy import SessionPolicy
from tests.test_telephony import SID, _app_session, _placed_call
from tests.test_telephony import tel as _tel_fixture
from tests.test_voice_transport import media_msg, start_msg

tel = _tel_fixture  # pytest fixture shared with the Phase 6 telephony tests
POLICY = SessionPolicy(disclosure_text="Hello, this is an AI assistant calling for Tel Co.")


def _issue(db: Session, call_id: str) -> tuple[VoiceSession, str]:
    call = db.get(TelephonyCall, uuid.UUID(call_id))
    assert call is not None
    session, raw = vs.issue_session(
        db,
        tenant_id=call.tenant_id,
        call=call,
        created_by=None,
        environment="production",
        policy=POLICY,
    )
    db.commit()
    return session, raw


def _start(call_sid: str, session: VoiceSession, **over: Any) -> str:
    msg = json.loads(start_msg(1))
    msg["start"].update(
        {
            "callSid": call_sid,
            "accountSid": SID,
            "customParameters": {"session_id": str(session.id)},
            **over,
        }
    )
    return json.dumps(msg)


def _stream(client: TestClient, raw: str, messages: list[str]) -> int | None:
    """Send messages, then read until the server closes. Returns the close code."""
    with client.websocket_connect(f"/api/v1/voice/stream/{raw}") as ws:
        for m in messages:
            ws.send_text(m)
        try:
            msg = ws.receive()
        except WebSocketDisconnect as exc:
            return exc.code
        return int(msg.get("code", 1000)) if msg["type"] == "websocket.close" else None


def _reload(db: Session, session_id: uuid.UUID) -> VoiceSession:
    db.expire_all()
    row = db.get(VoiceSession, session_id)
    assert row is not None
    return row


@pytest.mark.db
def test_stream_lifecycle_is_bound_single_use_and_persisted(
    tel: dict[str, Any], db_session: Session
) -> None:
    _, call = _placed_call(tel, uuid.uuid4().hex)
    session, raw = _issue(db_session, call["id"])
    assert session.state == "created" and session.stream_token_hash == vs.hash_token(raw)
    assert raw not in json.dumps(session.policy)  # only the hash is stored
    twiml = vs.stream_twiml(session, raw)
    assert f'url="wss://api.kvl.example/api/v1/voice/stream/{raw}"' in twiml

    code = _stream(
        tel["hook"],
        raw,
        [
            '{"event":"connected","protocol":"Call"}',
            _start(call["provider_call_id"], session),
            media_msg(2),
            media_msg(3),
            media_msg(4),
            json.dumps({"event": "dtmf", "sequenceNumber": "5", "dtmf": {"digit": "1"}}),
            json.dumps({"event": "stop", "sequenceNumber": "6", "stop": {}}),
        ],
    )
    assert code == 1000
    row = _reload(db_session, session.id)
    assert row.state == "completed" and row.termination_reason == "stream_stopped"
    assert row.provider_stream_id and row.started_at and row.ended_at
    assert row.stream_token_hash is None and row.stream_connected_at is not None
    assert row.counters["audio_in_frames"] == 3 and row.counters["dtmf"] == 1
    assert row.error_summary_safe is None
    events = db_session.scalars(
        select(VoiceSessionEvent)
        .where(VoiceSessionEvent.session_id == session.id)
        .order_by(VoiceSessionEvent.seq)
    ).all()
    assert [e.event_type for e in events] == [
        "session.created",
        "stream.started",
        "stream.connected",
        "stream.started",
        "stream.ended",
        "session.ended",
    ]
    assert [e.seq for e in events] == list(range(1, 7))
    # Events are redacted: no audio, no phone numbers.
    blob = json.dumps([e.details for e in events])
    assert "payload" not in blob and "+1415" not in blob

    # The token works once.
    with pytest.raises(WebSocketDisconnect) as exc:
        _stream(tel["hook"], raw, [])
    assert exc.value.code == 1008


@pytest.mark.db
def test_expired_unknown_and_unbound_tokens_are_refused(
    tel: dict[str, Any], db_session: Session
) -> None:
    _, call = _placed_call(tel, uuid.uuid4().hex)
    for bad in ("nope", "x" * 300):
        with pytest.raises(WebSocketDisconnect):
            _stream(tel["hook"], bad, [])

    expired, raw = _issue(db_session, call["id"])
    db_session.execute(
        text("UPDATE voice_sessions SET stream_token_expires_at = :t WHERE id = :i"),
        {"t": datetime.now(UTC) - timedelta(seconds=1), "i": expired.id},
    )
    db_session.commit()
    with pytest.raises(WebSocketDisconnect):
        _stream(tel["hook"], raw, [])
    assert _reload(db_session, expired.id).state == "created"  # untouched

    # A call with no provider call SID can never be bound to "any" stream.
    unbound, raw = _issue(db_session, call["id"])
    db_session.execute(
        text("UPDATE telephony_calls SET provider_call_id = NULL WHERE id = :i"),
        {"i": uuid.UUID(call["id"])},
    )
    db_session.commit()
    with pytest.raises(WebSocketDisconnect):
        _stream(tel["hook"], raw, [])
    row = _reload(db_session, unbound.id)
    assert row.state == "failed" and row.termination_reason == "binding_mismatch"


@pytest.mark.db
def test_stream_for_another_call_is_refused_and_recorded(
    tel: dict[str, Any], db_session: Session
) -> None:
    _, call = _placed_call(tel, uuid.uuid4().hex)
    session, raw = _issue(db_session, call["id"])
    code = _stream(tel["hook"], raw, [_start("CA" + "f" * 32, session)])
    assert code == 1008
    row = _reload(db_session, session.id)
    assert row.state == "failed" and row.termination_reason == "binding_mismatch"
    assert row.error_summary_safe == "The audio stream did not belong to this call and was refused."
    assert row.started_at is None


@pytest.mark.db
def test_voice_tables_are_tenant_isolated(tel: dict[str, Any], db_session: Session) -> None:
    _, call = _placed_call(tel, uuid.uuid4().hex)
    session, _ = _issue(db_session, call["id"])
    from app.db.session import set_rls_context

    app_db = _app_session()  # restricted kvl_app role, RLS enforced
    try:
        set_rls_context(app_db, tenant_id=str(uuid.uuid4()))
        for table in ("voice_sessions", "voice_session_events"):
            n = app_db.execute(text(f"SELECT count(*) FROM {table}")).scalar()  # noqa: S608
            assert n == 0, table
        app_db.rollback()
        set_rls_context(app_db, tenant_id=str(session.tenant_id))
        assert app_db.execute(text("SELECT count(*) FROM voice_sessions")).scalar() == 1
        # The claim function is the only cross-tenant door, and it needs the token.
        assert (
            app_db.execute(
                text("SELECT count(*) FROM kvl_voice_claim_stream(:h)"), {"h": "0" * 64}
            ).scalar()
            == 0
        )
    finally:
        app_db.close()
