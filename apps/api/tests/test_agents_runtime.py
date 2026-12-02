"""Phase 10.7/10.8 — agents in the Phase 8 runtime: an AI test call with `agent_id`
pins the published version (later publishes never change it), disabled agents cannot
start sessions, and a caller asking for a person triggers the agent's handoff
(`end_and_flag`) without asking the model or claiming a transfer."""

from __future__ import annotations

import copy
import json
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.voice.pipeline import VoicePipeline
from tests.auth_helpers import csrf
from tests.test_agents import GOOD, a
from tests.test_telephony import connected_provider, from_number
from tests.test_telephony import tel as _tel_fixture
from tests.test_voice_calls import CUSTOMER, body, v
from tests.test_voice_calls import keys as _keys_fixture
from tests.test_voice_pipeline import Call, FakeLlm, until

tel = _tel_fixture
keys = _keys_fixture


def publish(o: Any, t: str, agent_id: str, cfg: dict[str, Any]) -> dict[str, Any]:
    cur = o.get(a(t, f"/{agent_id}")).json()
    o.put(
        a(t, f"/{agent_id}/configuration"),
        json={"revision": cur["draft_revision"], "configuration": cfg},
        headers=csrf(o),
    )
    val = o.post(a(t, f"/{agent_id}/validate"), headers=csrf(o)).json()
    res = o.post(
        a(t, f"/{agent_id}/publish"),
        json={"revision": val["draft_revision"], "acknowledge_warnings": True},
        headers=csrf(o),
    )
    assert res.status_code == 200, res.text
    return res.json()  # type: ignore[no-any-return]


@pytest.mark.db
def test_test_call_pins_the_published_version(
    tel: dict[str, Any], keys: None, db_session: Session
) -> None:
    t, o = tel["t"], tel["owner"]
    p = connected_provider(o, t)
    num = from_number(o, t)
    agent = o.post(a(t), json={"name": "Visit booker"}, headers=csrf(o)).json()
    v1 = publish(o, t, agent["id"], GOOD)

    req = body(p, num, to=CUSTOMER, agent_id=agent["id"])
    req.pop("disclosure_text")  # the agent supplies it
    res = o.post(v(t, "/test-calls"), json=req, headers=csrf(o))
    assert res.status_code == 201, res.text
    sid = res.json()["session_id"]
    row = db_session.execute(
        text(
            "SELECT agent_id, agent_version_id, runtime_config, policy"
            " FROM voice_sessions WHERE id = :i"
        ),
        {"i": sid},
    ).one()
    assert str(row[0]) == agent["id"] and str(row[1]) == v1["id"]
    assert "Book a free water-test visit" in row[2]["instructions"]
    assert row[2]["handoff_message"].startswith("Hamari team") and row[3][
        "disclosure_text"
    ].startswith("Namaste")

    cfg = copy.deepcopy(GOOD)
    cfg["identity"]["objective"] = "Sell AMC plans"
    v2 = publish(o, t, agent["id"], cfg)
    assert v2["version_number"] == 2
    again = db_session.execute(
        text("SELECT agent_version_id, runtime_config FROM voice_sessions WHERE id = :i"),
        {"i": sid},
    ).one()
    assert (
        str(again[0]) == v1["id"] and "Book a free water-test visit" in again[1]["instructions"]
    )  # pinned

    o.post(a(t, f"/{agent['id']}/disable"), headers=csrf(o))
    blocked = o.post(
        v(t, "/test-calls"), json={**req, "idempotency_key": "k" * 20}, headers=csrf(o)
    )
    assert blocked.json()["error"]["code"] == "agent_unavailable"
    adhoc = body(p, num, to=CUSTOMER)
    adhoc.pop("disclosure_text")
    assert (
        o.post(v(t, "/test-calls"), json=adhoc, headers=csrf(o)).json()["error"]["code"]
        == "invalid_voice_config"
    )


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
@pytest.mark.parametrize(
    "phrase",
    ["mujhe kisi insaan se baat karni hai", "Can I speak to a real person?", "मैनेजर से बात कराओ"],
)
async def test_handoff_ends_politely_and_flags(phrase: str, anyio_backend: str) -> None:
    msg = "Hamari team aapse jald sampark karegi. Dhanyavaad."
    call = Call(llm=FakeLlm([["should not be used"]]), handoff_message=msg)
    await call.start()
    await until(lambda: call.sm.state == "listening")
    call.stt.session.say(phrase, "hi")
    result = await __import__("asyncio").wait_for(call.task, 5)
    call.echo.cancel()
    assert result.reason == "closed_by_engine" and call.handed_off
    assert call.pipeline.end_reason == "handoff_requested" and call.llm.requests == []
    assert call.tts.spoken[-1] == msg
    assert json.dumps(call.pipeline.transcript).count("transfer") == 0


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_no_handoff_when_not_configured(anyio_backend: str) -> None:
    call = Call(llm=FakeLlm([["Main aapki madad kar sakti hoon."]]))
    await call.start()
    await until(lambda: call.sm.state == "listening")
    call.stt.session.say("Can I speak to a real person?", "en")
    await until(lambda: len(call.llm.requests) == 1, timeout=5)  # the model answers instead
    assert not call.handed_off and isinstance(call.pipeline, VoicePipeline)
    await call.stop()
