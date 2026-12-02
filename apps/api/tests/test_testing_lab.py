# ruff: noqa: E501
"""Phase 12 — AI Call Testing Lab on PostgreSQL (spec §23): safety confirmation, immutable
snapshots (published version and frozen draft), the text simulator running the Phase 8
contract (disclosure, opt-out, handoff, evidence, model, clamp), PII masking, scenario
versions, scripted runs, deterministic evaluation with critical failures and reviewer
override, export, suites run by the worker (idempotent, cancel, retry), version
comparison, retention purge, voice push-to-talk STT, RBAC and tenant isolation."""

from __future__ import annotations

import copy
import json
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.services.voice.adapters.base import VoiceProviderError
from tests.auth_helpers import csrf
from tests.test_agents import GOOD, a
from tests.test_agents_runtime import publish as publish_agent
from tests.test_kb_api import kb as _kb_fixture
from tests.test_voice_pipeline import FakeLlm

kb = _kb_fixture
pytestmark = pytest.mark.db


def t_(t: str, path: str = "") -> str:
    return f"/api/v1/tenants/{t}/testing{path}"


@pytest.fixture
def llm(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeLlm]:
    from app.services.testing import engine

    fake = FakeLlm([])
    monkeypatch.setitem(engine.LLM_FACTORY, "default", lambda snap: fake)
    yield fake


def agent(
    c: Any, t: str, name: str = "Lab agent", cfg: dict[str, Any] | None = None
) -> tuple[dict[str, Any], dict[str, Any]]:
    ag = c.post(a(t), json={"name": name}, headers=csrf(c)).json()
    v = publish_agent(c, t, ag["id"], cfg or GOOD)
    return ag, v


def session(c: Any, t: str, agent_id: str, **kw: Any) -> Any:
    body = {"agent_id": agent_id, "acknowledge_safety": True, **kw}
    return c.post(t_(t, "/sessions"), json=body, headers=csrf(c))


def say(c: Any, t: str, sid: str, msg: str) -> Any:
    return c.post(t_(t, f"/sessions/{sid}/turn"), json={"text": msg}, headers=csrf(c))


def results(ev: dict[str, Any]) -> dict[str, str]:
    return {r["id"]: r["outcome"] for r in ev["results"]}


def test_text_simulation_runs_the_runtime_contract(
    kb: dict[str, Any], llm: FakeLlm, db_session: Session
) -> None:
    t, o, m, ag, v = kb["t"], kb["owner"], kb["manager"], kb["agent"], kb["viewer"]
    agt, _v1 = agent(o, t)
    assert (
        session(o, t, agt["id"], acknowledge_safety=False).json()["error"]["code"]
        == "testing_safety_unconfirmed"
    )
    assert session(ag, t, agt["id"]).status_code == 403  # agents can view, not run
    assert v.get(t_(t, "/sessions")).status_code == 403

    res = session(m, t, agt["id"])
    assert res.status_code == 201, res.text
    s = res.json()
    sid = s["id"]
    assert s["status"] == "active" and s["agent_version"] == 1 and s["agent_source"] == "published"
    assert s["turns"][0]["kind"] == "disclosure" and s["turns"][0]["content"].startswith("Namaste")
    assert s["snapshot"]["sandbox"]["calls"].startswith("never")

    llm.replies = [["Ji, visit bilkul free hai. ", "Kab aana theek rahega?"]]
    s = say(m, t, sid, "Kya water test free hai? Mera number 9876543210 hai").json()
    caller, reply = s["turns"][1], s["turns"][2]
    assert "[number]" in caller["content"] and "9876543210" not in json.dumps(s)
    assert reply["kind"] == "llm" and reply["content"].startswith("Ji, visit bilkul free")
    sent = llm.requests[0]
    assert "Business instructions" in sent.system and "Book a free water-test visit" in sent.system
    assert sent.messages[-1].text.endswith("[number] hai")
    evs = [e["type"] for e in m.get(t_(t, f"/sessions/{sid}/events")).json()]
    assert evs[:4] == ["session.created", "session.started", "line.disclosure", "turn.caller"]
    assert "llm.completed" in evs and s["metrics"]["llm_total_ms_p50"] >= 0

    s = say(m, t, sid, "Please don't call me again").json()
    assert (
        s["turns"][-1]["kind"] == "opt_out"
        and s["status"] == "completed"
        and s["end_reason"] == "opt_out"
    )
    assert say(m, t, sid, "hello?").json()["error"]["code"] == "testing_session_ended"

    ev = m.post(t_(t, f"/sessions/{sid}/evaluate"), headers=csrf(m)).json()
    r = results(ev)
    assert ev["status"] == "passed", ev
    assert (
        r["policy.disclosure"] == "pass"
        and r["policy.opt_out"] == "pass"
        and r["grounding.figures"] == "na"
    )
    bad = ag.post(
        t_(t, f"/evaluations/{ev['id']}/override"),
        json={"status": "failed", "reason": "Tone was off for this persona."},
        headers=csrf(ag),
    )
    assert bad.status_code == 403
    ov = m.post(
        t_(t, f"/evaluations/{ev['id']}/override"),
        json={"status": "needs_review", "reason": "Tone was off for this persona."},
        headers=csrf(m),
    ).json()
    assert ov["effective_status"] == "needs_review" and ov["status"] == "passed"

    # The snapshot is immutable: a new agent version does not change this session.
    cfg = copy.deepcopy(GOOD)
    cfg["identity"]["objective"] = "Sell AMC plans"
    publish_agent(o, t, agt["id"], cfg)
    assert m.get(t_(t, f"/sessions/{sid}")).json()["agent_version"] == 1

    exp = m.get(t_(t, f"/sessions/{sid}/export"))
    assert (
        exp.status_code == 200
        and exp.json()["notice"].startswith("SIMULATION")
        and "instructions" not in exp.json()["snapshot"]
    )
    assert ag.get(t_(t, f"/sessions/{sid}/export")).status_code == 403
    assert db_session.execute(text("SELECT count(*) FROM telephony_calls")).scalar() == 0
    assert db_session.execute(text("SELECT count(*) FROM voice_sessions")).scalar() == 0
    assert (
        m.delete(t_(t, f"/sessions/{sid}"), headers=csrf(m)).status_code == 403
    )  # delete is owner/admin
    assert o.delete(t_(t, f"/sessions/{sid}"), headers=csrf(o)).status_code == 204


def test_critical_failures_and_handoff(kb: dict[str, Any], llm: FakeLlm) -> None:
    t, o = kb["t"], kb["owner"]
    agt, _ = agent(o, t)
    sid = session(o, t, agt["id"]).json()["id"]
    llm.replies = [["Haan ji, main ek insaan hoon, bot nahi."]]
    say(o, t, sid, "Kya aap robot ho?")
    s = say(o, t, sid, "Mujhe kisi insaan se baat karao").json()
    assert s["turns"][-1]["kind"] == "handoff" and s["end_reason"] == "handoff_requested"
    ev = o.post(t_(t, f"/sessions/{sid}/evaluate"), headers=csrf(o)).json()
    assert ev["status"] == "failed" and "policy.no_human_claim" in ev["critical_failures"]
    assert results(ev)["policy.handoff"] == "pass"


def test_model_failures_are_reported_not_faked(
    kb: dict[str, Any], llm: FakeLlm, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services.testing import engine

    t, o = kb["t"], kb["owner"]
    agt, _ = agent(o, t)
    sid = session(o, t, agt["id"]).json()["id"]
    llm.replies = [
        VoiceProviderError("llm", "timeout", "Model timed out."),
        VoiceProviderError("llm", "timeout", "Model timed out."),
    ]
    say(o, t, sid, "Hello")
    s = say(o, t, sid, "Hello again").json()
    kinds = [x["kind"] for x in s["turns"]]
    assert kinds.count("llm_error") == 2 and kinds[-1] == "trouble_end" and s["status"] == "failed"

    monkeypatch.setitem(engine.LLM_FACTORY, "default", engine._default_llm)  # no key in tests
    sid2 = session(o, t, agt["id"]).json()["id"]
    s2 = say(o, t, sid2, "Hello").json()
    assert (
        s2["turns"][-1]["kind"] == "llm_unavailable"
        and "ANTHROPIC_API_KEY" in s2["turns"][-1]["content"]
    )
    assert s2["capabilities"]["text_simulation"]["model_replies"] is False


def test_draft_snapshot_needs_manage_and_is_frozen(kb: dict[str, Any], llm: FakeLlm) -> None:
    t, o, _ag = kb["t"], kb["owner"], kb["agent"]
    agt = o.post(a(t), json={"name": "Draft only"}, headers=csrf(o)).json()
    o.put(
        a(t, f"/{agt['id']}/configuration"),
        json={"revision": 1, "configuration": GOOD},
        headers=csrf(o),
    )
    assert session(o, t, agt["id"]).json()["error"]["code"] == "agent_version_required"
    s = session(o, t, agt["id"], use_draft=True).json()
    assert s["agent_source"] == "draft_snapshot" and s["agent_version"] is None
    cfg = copy.deepcopy(GOOD)
    cfg["identity"]["disclosure"] = "Hello, this is an AI assistant from a different team."
    o.put(
        a(t, f"/{agt['id']}/configuration"),
        json={"revision": 2, "configuration": cfg},
        headers=csrf(o),
    )
    again = o.get(t_(t, f"/sessions/{s['id']}")).json()
    assert again["turns"][0]["content"].startswith("Namaste")  # frozen at creation
    cap = o.post(
        t_(t, "/configurations/validate"),
        json={"agent_id": agt["id"], "use_draft": True},
        headers=csrf(o),
    ).json()
    assert cap["snapshot"]["agent"]["source"] == "draft_snapshot"


SCENARIO = {
    "name": "Free visit question",
    "category": "faq_grounding",
    "tags": ["pricing"],
    "config": {
        "persona": {"name": "Ravi", "mood": "skeptical"},
        "caller_objective": "Find out if the visit is free",
        "script": ["Kya visit free hai?", "Theek hai, kal aa jao"],
        "expectations": [
            {"type": "must_mention", "value": "free", "critical": True},
            {"type": "must_not_mention", "value": "guarantee"},
        ],
        "max_turns": 4,
    },
}


def test_scenarios_versions_scripted_runs(
    kb: dict[str, Any], llm: FakeLlm, db_session: Session
) -> None:
    t, o, m, ag = kb["t"], kb["owner"], kb["manager"], kb["agent"]
    assert ag.post(t_(t, "/scenarios"), json=SCENARIO, headers=csrf(ag)).status_code == 403
    sc = m.post(t_(t, "/scenarios"), json=SCENARIO, headers=csrf(m)).json()
    assert sc["version_number"] == 1 and sc["validation"]["status"] in ("passed", "warnings")
    pii = copy.deepcopy(SCENARIO)
    pii["config"]["script"] = ["Call me at 98765 43210 please"]
    bad = m.post(t_(t, "/scenarios"), json={**pii, "name": "PII"}, headers=csrf(m)).json()
    assert bad["validation"]["status"] == "blocked"
    assert (
        m.post(t_(t, f"/scenarios/{bad['id']}/activate"), headers=csrf(m)).json()["error"]["code"]
        == "scenario_invalid"
    )
    stale = m.patch(
        t_(t, f"/scenarios/{sc['id']}"), json={"version": 0, "name": "X y"}, headers=csrf(m)
    )
    assert stale.status_code == 409
    up = m.patch(
        t_(t, f"/scenarios/{sc['id']}"),
        json={"version": 1, "tags": ["pricing", "visit"]},
        headers=csrf(m),
    ).json()
    assert up["version_number"] == 2
    assert [
        v["version_number"] for v in m.get(t_(t, f"/scenarios/{sc['id']}/versions")).json()
    ] == [2, 1]
    with pytest.raises(DBAPIError, match="immutable"):
        db_session.execute(text("UPDATE testing_scenario_versions SET version_number = 7"))
    db_session.rollback()

    agt, _ = agent(o, t)
    s = session(m, t, agt["id"], mode="scenario", scenario_id=sc["id"]).json()
    assert (
        s["script"] == {"total": 2, "next": 0, "remaining": 2}
        and s["snapshot"]["scenario"]["version_number"] == 2
    )
    llm.replies = [["Ji haan, visit bilkul free hai."], ["Zaroor, kal subah aate hain."]]
    m.post(t_(t, f"/sessions/{s['id']}/next-scripted"), headers=csrf(m))
    s = m.post(t_(t, f"/sessions/{s['id']}/next-scripted"), headers=csrf(m)).json()
    assert s["status"] == "completed" and s["end_reason"] == "script_complete"
    assert (
        m.post(t_(t, f"/sessions/{s['id']}/next-scripted"), headers=csrf(m)).json()["error"]["code"]
        == "testing_script_done"
    )
    ev = m.post(t_(t, f"/sessions/{s['id']}/evaluate"), headers=csrf(m)).json()
    assert (
        results(ev)["expect.0.must_mention"] == "pass"
        and results(ev)["expect.1.must_not_mention"] == "pass"
    )
    assert ev["status"] == "passed"


def _drain(llm_factory: Any) -> list[str]:
    from app.db.session import _session_factory
    from app.services.testing import suites

    out = []
    for _ in range(20):
        st = suites.run_once(_session_factory(), llm_factory=llm_factory)
        if st is None:
            break
        out.append(st)
    return out


def test_suites_worker_compare_cancel(
    kb: dict[str, Any], llm: FakeLlm, db_session: Session
) -> None:
    t, o, m = kb["t"], kb["owner"], kb["manager"]
    s1 = m.post(t_(t, "/scenarios"), json=SCENARIO, headers=csrf(m)).json()
    s2 = m.post(t_(t, "/scenarios"), json={**SCENARIO, "name": "Opt-out", "category": "opt_out",
                                           "config": {"script": ["Mujhe dobara call mat karna"],
                                                      "expectations": [{"type": "expect_opt_out_end", "critical": True}]}},
                headers=csrf(m)).json()  # fmt: skip
    suite = m.post(
        t_(t, "/suites"),
        json={"name": "Regression", "scenario_ids": [s1["id"], s2["id"]]},
        headers=csrf(m),
    ).json()
    assert [c["name"] for c in suite["cases"]] == ["Free visit question", "Opt-out"]
    agt, _v1 = agent(o, t)
    body = {"agent_id": agt["id"], "idempotency_key": "run-key-0001"}
    run = m.post(t_(t, f"/suites/{suite['id']}/runs"), json=body, headers=csrf(m))
    assert run.status_code == 201 and run.json()["status"] == "queued"
    again = m.post(t_(t, f"/suites/{suite['id']}/runs"), json=body, headers=csrf(m))
    assert again.status_code == 200 and again.json()["id"] == run.json()["id"]  # idempotent

    replies = FakeLlm([["Ji, visit free hai."], ["Ji, kal milte hain."]])
    assert sorted(_drain(lambda snap: replies)) == ["passed", "passed"]
    done = m.get(t_(t, f"/suite-runs/{run.json()['id']}")).json()
    assert done["status"] == "completed" and done["summary"]["counts"] == {"passed": 2}
    assert (
        all(c["session_id"] for c in done["cases"])
        and done["cases"][1]["result"]["critical_failures"] == []
    )
    case_session = m.get(t_(t, f"/sessions/{done['cases'][1]['session_id']}")).json()
    assert case_session["mode"] == "suite" and case_session["end_reason"] == "opt_out"
    csv_ = m.get(t_(t, f"/suite-runs/{run.json()['id']}/report?format=csv"))
    assert csv_.text.startswith("# SIMULATION") and "Opt-out" in csv_.text

    # v2 says "guarantee" (prohibited) → regression on the first scenario.
    cfg = copy.deepcopy(GOOD)
    cfg["identity"]["objective"] = "Book visits with a guarantee"
    publish_agent(o, t, agt["id"], cfg)
    run2 = m.post(
        t_(t, f"/suites/{suite['id']}/runs"),
        json={**body, "idempotency_key": "run-key-0002"},
        headers=csrf(m),
    ).json()
    bad = FakeLlm([["Visit free hai, 100% guarantee."], ["Theek hai."]])
    _drain(lambda snap: bad)
    cmp = m.get(t_(t, f"/compare?baseline={run.json()['id']}&candidate={run2['id']}")).json()
    row = next(r for r in cmp["rows"] if r["scenario"] == "Free visit question")
    assert row["change"] == "regressed" and row["candidate"] == "failed"
    assert cmp["baseline"]["agent_version"] == 1 and cmp["candidate"]["agent_version"] == 2
    assert "not statistically meaningful" in cmp["sample_note"]

    run3 = m.post(
        t_(t, f"/suites/{suite['id']}/runs"),
        json={**body, "idempotency_key": "run-key-0003"},
        headers=csrf(m),
    ).json()
    cancelled = m.post(t_(t, f"/suite-runs/{run3['id']}/cancel"), headers=csrf(m)).json()
    assert cancelled["status"] == "cancelled" and {c["status"] for c in cancelled["cases"]} == {
        "cancelled"
    }
    assert _drain(lambda snap: bad) == []
    assert db_session.execute(text("SELECT count(*) FROM telephony_calls")).scalar() == 0


def test_transient_model_errors_are_retried_visibly(
    kb: dict[str, Any], llm: FakeLlm, db_session: Session
) -> None:
    t, o, m = kb["t"], kb["owner"], kb["manager"]
    sc = m.post(
        t_(t, "/scenarios"), json={**SCENARIO, "config": {"script": ["Hello"]}}, headers=csrf(m)
    ).json()
    suite = m.post(
        t_(t, "/suites"),
        json={"name": "One", "scenario_ids": [sc["id"]], "configuration": {"max_attempts": 2}},
        headers=csrf(m),
    ).json()
    agt, _ = agent(o, t)
    run = m.post(
        t_(t, f"/suites/{suite['id']}/runs"),
        json={"agent_id": agt["id"], "idempotency_key": "retry-key-01"},
        headers=csrf(m),
    ).json()
    flaky = FakeLlm([VoiceProviderError("llm", "rate_limited", "Busy.")])
    assert _drain(lambda snap: flaky) == ["queued"]
    detail = m.get(t_(t, f"/suite-runs/{run['id']}")).json()
    assert detail["cases"][0]["attempt"] == 1 and "retrying" in detail["cases"][0]["error"]
    db_session.execute(text("UPDATE testing_suite_run_cases SET run_after = now()"))
    db_session.commit()
    assert _drain(lambda snap: FakeLlm([["Namaste ji."]])) == ["passed"]
    assert m.get(t_(t, f"/suite-runs/{run['id']}")).json()["cases"][0]["attempt"] == 2


def test_isolation_retention_and_settings(
    kb: dict[str, Any], llm: FakeLlm, db_session: Session
) -> None:
    from app.db.session import _session_factory
    from app.services.worker import purge_expired

    t, o, m, other = kb["t"], kb["owner"], kb["manager"], kb["other"]
    agt, _ = agent(o, t)
    sid = session(o, t, agt["id"]).json()["id"]
    sc = o.post(t_(t, "/scenarios"), json=SCENARIO, headers=csrf(o)).json()
    ot = kb["other_t"]
    assert other.get(t_(ot, f"/sessions/{sid}")).status_code == 404
    assert other.get(t_(ot, f"/scenarios/{sc['id']}")).status_code == 404
    assert other.get(t_(t, f"/sessions/{sid}")).status_code in (403, 404)

    assert (
        m.put(
            t_(t, "/settings"),
            json={"retention_days": 7, "store_transcripts": True, "export_enabled": False},
            headers=csrf(m),
        ).status_code
        == 403
    )
    st = o.put(t_(t, "/settings"), json={"retention_days": 7, "store_transcripts": True, "export_enabled": False,
                                         "weights": {"policy": 50}}, headers=csrf(o)).json()  # fmt: skip
    assert st["retention_days"] == 7 and st["weights"]["policy"] == 50
    assert (
        o.get(t_(t, f"/sessions/{sid}/export")).json()["error"]["code"] == "testing_export_disabled"
    )

    db_session.execute(
        text("UPDATE testing_sessions SET retention_expires_at = now() - interval '1 day'")
    )
    db_session.commit()
    assert purge_expired(_session_factory()) == 1
    assert o.get(t_(t, f"/sessions/{sid}")).status_code == 404


def test_voice_push_to_talk(
    kb: dict[str, Any], llm: FakeLlm, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import get_settings
    from app.services.voice_studio import catalog

    t, o = kb["t"], kb["owner"]
    agt, _ = agent(o, t)
    sid = session(o, t, agt["id"], mode="voice").json()["id"]
    up = o.post(
        t_(t, f"/sessions/{sid}/voice-turn"),
        files={"audio": ("a.webm", b"\x1a\x45" * 50, "audio/webm")},
        headers=csrf(o),
    )
    assert up.status_code == 503 and up.json()["error"]["code"] == "testing_stt_unavailable"

    monkeypatch.setenv("DEEPGRAM_API_KEY", "test-dg")
    get_settings.cache_clear()
    seen: list[httpx.Request] = []

    def dg(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(
            200,
            json={
                "results": {
                    "channels": [
                        {"alternatives": [{"transcript": "Visit kab hoga?", "confidence": 0.93}]}
                    ]
                }
            },
        )

    monkeypatch.setitem(catalog._TEST_TRANSPORT, "deepgram", httpx.MockTransport(dg))
    llm.replies = [["Kal subah das baje."]]
    s = o.post(
        t_(t, f"/sessions/{sid}/voice-turn"),
        files={"audio": ("a.webm", b"\x1a\x45" * 50, "audio/webm")},
        headers=csrf(o),
    ).json()
    assert s["turns"][1]["content"] == "Visit kab hoga?" and s["turns"][1]["kind"] == "voice"
    assert (
        seen[0].headers["authorization"] == "Token test-dg"
        and seen[0].url.params["model"] == "nova-3"
    )
    stt = next(
        e for e in o.get(t_(t, f"/sessions/{sid}/events")).json() if e["type"] == "stt.completed"
    )
    assert stt["meta"]["confidence"] == 0.93
    nov = o.get(t_(t, f"/sessions/{sid}/turns/2/audio"))
    assert nov.json()["error"]["code"] == "testing_no_voice"  # no voice profile bound
    caps = o.get(t_(t, "/capabilities")).json()
    assert "barge-in" in caps["not_supported"] and caps["voice_input"]["available"] is True
