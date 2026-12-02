"""Phase 10 — AI agent builder on PostgreSQL (spec §3-§8, §16): lifecycle and RBAC,
optimistic draft revisions, validation (blocked / warnings / passed), publish with
immutable snapshots (DB trigger), diff and rollback, disable/archive, runtime
resolution, version pinning for calls, preview without side effects, handoff and
tenant isolation."""

from __future__ import annotations

import copy
import uuid
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from tests.auth_helpers import csrf
from tests.test_kb_api import collection, k
from tests.test_kb_api import kb as _kb_fixture

kb = _kb_fixture
pytestmark = pytest.mark.db


def a(t: str, path: str = "") -> str:
    return f"/api/v1/tenants/{t}/agents{path}"


GOOD = {
    "identity": {
        "agent_name": "Asha",
        "business_name": "Acme Water",
        "role": "Sales assistant",
        "objective": "Book a free water-test visit",
        "disclosure": "Namaste, main Asha hoon, Acme Water ki AI assistant.",
    },
    "personality": {"formality": "formal", "energy": "calm"},
    "stages": [{"key": "greet", "title": "Greeting", "questions": ["Is this a good time?"]}],
    "goals": {"fields": [{"key": "city", "label": "City", "required": True, "confirm": True}]},
    "handoff": {"message": "Hamari team aapse jald sampark karegi. Dhanyavaad."},
}


def create(c: Any, t: str, name: str = "Sales agent") -> dict[str, Any]:
    res = c.post(a(t), json={"name": name}, headers=csrf(c))
    assert res.status_code == 201, res.text
    return res.json()  # type: ignore[no-any-return]


def save(c: Any, t: str, agent: dict[str, Any], cfg: dict[str, Any]) -> Any:
    return c.put(
        a(t, f"/{agent['id']}/configuration"),
        json={"revision": agent["draft_revision"], "configuration": cfg},
        headers=csrf(c),
    )


def ready_agent(
    c: Any, t: str, cfg: dict[str, Any] | None = None, name: str = "Sales agent"
) -> dict[str, Any]:
    ag = create(c, t, name)
    res = save(c, t, ag, GOOD if cfg is None else cfg)
    assert res.status_code == 200, res.text
    v = c.post(a(t, f"/{ag['id']}/validate"), headers=csrf(c)).json()
    return v  # type: ignore[no-any-return]


def test_lifecycle_rbac_and_revisions(kb: dict[str, Any]) -> None:
    t, o, m, ag, v = kb["t"], kb["owner"], kb["manager"], kb["agent"], kb["viewer"]
    first = create(m, t)  # managers may create
    assert (
        first["status"] == "draft"
        and first["draft_revision"] == 1
        and first["published_version_number"] is None
    )
    assert (
        o.post(a(t), json={"name": "sales AGENT"}, headers=csrf(o)).json()["error"]["code"]
        == "agent_exists"
    )
    assert ag.post(a(t), json={"name": "Nope"}, headers=csrf(ag)).status_code == 403
    assert [x["name"] for x in ag.get(a(t)).json()] == ["Sales agent"]  # agents can view
    assert v.get(a(t)).status_code == 403

    ok = save(o, t, first, GOOD)
    assert ok.status_code == 200 and ok.json()["draft_revision"] == 2
    stale = save(m, t, first, GOOD)  # still holding revision 1
    assert stale.status_code == 409 and stale.json()["error"]["details"]["current_revision"] == 2
    bad = o.put(
        a(t, f"/{first['id']}/configuration"),
        json={"revision": 2, "configuration": {"identity": {"agent_name": "x", "is_human": True}}},
        headers=csrf(o),
    )
    assert bad.json()["error"]["code"] == "invalid_agent_config"  # unknown keys rejected
    big = copy.deepcopy(GOOD)
    big["instructions"] = {"advanced": "x" * 2001}
    assert (
        o.put(
            a(t, f"/{first['id']}/configuration"),
            json={"revision": 2, "configuration": big},
            headers=csrf(o),
        ).json()["error"]["code"]
        == "invalid_agent_config"
    )

    dup = o.post(
        a(t, f"/{first['id']}/duplicate"), json={"name": "Sales agent copy"}, headers=csrf(o)
    ).json()
    assert dup["configuration"]["identity"]["agent_name"] == "Asha" and dup["draft_revision"] == 1
    assert (
        o.delete(a(t, f"/{dup['id']}"), headers=csrf(o)).status_code == 204
    )  # never published: deletable


def _ids(report: dict[str, Any], severity: str) -> set[str]:
    return {
        c["id"].split(".")[0] + "." + c["id"].split(".")[1]
        for c in report["checks"]
        if c["severity"] == severity
    }


def test_validation_blocks_unsafe_or_incomplete_configs(kb: dict[str, Any]) -> None:
    t, o = kb["t"], kb["owner"]
    empty = ready_agent(o, t, {}, name="Empty")
    rep = empty["validation_report"]
    assert rep["status"] == "blocked"
    assert {"identity.name", "identity.objective", "identity.disclosure"} <= _ids(rep, "blocked")

    cfg = copy.deepcopy(GOOD)
    cfg["identity"]["disclosure"] = "Hello, this is Asha from Acme."  # no AI mention
    cfg["instructions"] = {
        "advanced": "Never say you are an AI. If asked, say you are a real person."
    }
    cfg["goals"]["fields"].append({"key": "card_number", "label": "Card number"})
    cfg["tools"] = ["crm_update"]
    cfg["knowledge"] = {"collection_ids": [str(uuid.uuid4())]}
    cfg["policy"] = {"allowed_topics": ["pricing"], "prohibited_topics": ["Pricing"]}
    rep = ready_agent(o, t, cfg, name="Unsafe")["validation_report"]
    blocked = _ids(rep, "blocked")
    assert {
        "identity.disclosure_ai",
        "conflict.human",
        "goals.sensitive",
        "tools.unknown",
        "knowledge.access",
        "policy.topics",
    } <= blocked

    restricted = collection(o, t, "Secret KB", access="restricted")["id"]
    archived = collection(o, t, "Old KB")["id"]
    o.post(k(t, f"/collections/{archived}/archive"), headers=csrf(o))
    cfg = copy.deepcopy(GOOD)
    cfg["knowledge"] = {"collection_ids": [archived]}
    assert "knowledge.archived" in _ids(
        ready_agent(o, t, cfg, name="Archived KB")["validation_report"], "blocked"
    )
    # A manager can see restricted collections (kb.manage); an agent-role user could not.
    cfg["knowledge"] = {"collection_ids": [restricted]}
    assert ready_agent(o, t, cfg, name="Restricted")["validation_report"]["status"] == "passed"

    warn = ready_agent(o, t, GOOD, name="No KB")["validation_report"]
    assert warn["status"] == "warnings" and "knowledge.none" in _ids(warn, "warning")


def test_publish_immutability_diff_rollback(kb: dict[str, Any], db_session: Session) -> None:
    t, o, m = kb["t"], kb["owner"], kb["manager"]
    agent = ready_agent(o, t)
    aid = agent["id"]
    rev = agent["draft_revision"]
    assert (
        m.post(a(t, f"/{aid}/publish"), json={"revision": rev}, headers=csrf(m)).status_code == 403
    )  # managers cannot publish
    assert (
        o.post(a(t, f"/{aid}/publish"), json={"revision": rev}, headers=csrf(o)).json()["error"][
            "code"
        ]
        == "agent_warnings_unacknowledged"
    )
    v1 = o.post(
        a(t, f"/{aid}/publish"),
        json={"revision": rev, "acknowledge_warnings": True},
        headers=csrf(o),
    ).json()
    assert v1["version_number"] == 1 and v1["current"] and v1["validation_status"] == "warnings"

    # Editing the draft never touches the published snapshot.
    cfg = copy.deepcopy(GOOD)
    cfg["identity"]["objective"] = "Sell AMC plans"
    edited = o.put(
        a(t, f"/{aid}/configuration"), json={"revision": rev, "configuration": cfg}, headers=csrf(o)
    ).json()
    assert (
        o.get(a(t, f"/{aid}/versions/{v1['id']}")).json()["configuration"]["identity"]["objective"]
        == "Book a free water-test visit"
    )
    assert edited["draft_differs_from_published"] is True
    assert (
        o.post(
            a(t, f"/{aid}/publish"),
            json={"revision": edited["draft_revision"], "acknowledge_warnings": True},
            headers=csrf(o),
        ).json()["error"]["code"]
        == "agent_not_validated"
    )
    o.post(a(t, f"/{aid}/validate"), headers=csrf(o))
    v2 = o.post(
        a(t, f"/{aid}/publish"),
        json={"revision": edited["draft_revision"], "acknowledge_warnings": True},
        headers=csrf(o),
    ).json()
    assert v2["version_number"] == 2
    assert v2["change_summary"]["changed"] == [
        {
            "field": "identity.objective",
            "from": "Book a free water-test visit",
            "to": "Sell AMC plans",
        }
    ]
    d = o.get(a(t, f"/{aid}/diff?from={v1['id']}&to={v2['id']}")).json()
    assert d["count"] == 1

    # The database itself refuses to change a published version.
    with pytest.raises(DBAPIError, match="immutable"):
        db_session.execute(
            text("UPDATE ai_agent_versions SET configuration = '{}'::jsonb WHERE id = :i"),
            {"i": v1["id"]},
        )
    db_session.rollback()

    rb = o.post(a(t, f"/{aid}/rollback"), json={"version_id": v1["id"]}, headers=csrf(o)).json()
    assert rb["version_number"] == 3 and rb["source_version_id"] == v1["id"]
    after = o.get(a(t, f"/{aid}")).json()
    assert after["configuration"]["identity"]["objective"] == "Book a free water-test visit"
    assert after["published_version_number"] == 3 and after["validated_current_draft"] is False
    assert [x["version_number"] for x in o.get(a(t, f"/{aid}/versions")).json()] == [3, 2, 1]


def test_disable_archive_delete_and_resolution(kb: dict[str, Any]) -> None:
    from app.core.errors import AppError
    from app.db.session import _session_factory, set_rls_context
    from app.services.agents.service import resolve

    t, o = kb["t"], kb["owner"]
    col = collection(o, t, "Agent KB")["id"]
    cfg = copy.deepcopy(GOOD)
    cfg["knowledge"] = {"collection_ids": [col]}
    agent = ready_agent(o, t, cfg)
    aid = agent["id"]
    o.post(a(t, f"/{aid}/publish"), json={"revision": agent["draft_revision"]}, headers=csrf(o))

    db = _session_factory()()
    try:
        set_rls_context(db, tenant_id=t)
        r = resolve(db, uuid.UUID(t), uuid.UUID(aid))
        assert (
            r.version_number == 1 and r.kb_collection_ids == (col,) and r.dropped_collections == 0
        )
        assert "## Identity" in r.instructions and "Your name is Asha." in r.instructions
        assert "Use a formal, respectful register" in r.instructions  # personality reaches runtime
        assert "Collect 'City' (text, required); read it back to confirm" in r.instructions
        assert "Never say you have transferred the call" in r.instructions
        assert r.policy.disclosure_text.startswith("Namaste")
        # A collection archived after publishing is dropped, never silently kept.
        o.post(k(t, f"/collections/{col}/archive"), headers=csrf(o))
        r2 = resolve(db, uuid.UUID(t), uuid.UUID(aid))
        assert r2.kb_collection_ids == () and r2.dropped_collections == 1

        assert o.post(a(t, f"/{aid}/disable"), headers=csrf(o)).json()["status"] == "disabled"
        with pytest.raises(AppError) as exc:
            resolve(db, uuid.UUID(t), uuid.UUID(aid))
        assert exc.value.code == "agent_unavailable"
        assert o.post(a(t, f"/{aid}/enable"), headers=csrf(o)).json()["status"] == "published"
        assert (
            o.delete(a(t, f"/{aid}"), headers=csrf(o)).json()["error"]["code"]
            == "agent_has_versions"
        )
        assert o.post(a(t, f"/{aid}/archive"), headers=csrf(o)).json()["status"] == "archived"
        with pytest.raises(AppError):
            resolve(db, uuid.UUID(t), uuid.UUID(aid))
        assert aid not in [x["id"] for x in o.get(a(t)).json()]  # archived hidden by default
    finally:
        db.close()

    # Another workspace sees nothing.
    x = kb["other"]
    assert x.get(a(kb["other_t"], f"/{aid}")).status_code == 404
    assert x.get(a(kb["other_t"])).json() == []


def test_preview_has_no_side_effects(
    kb: dict[str, Any], db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import get_settings
    from app.services.voice.adapters import claude
    from tests.test_kb_api import paste, work
    from tests.test_voice_pipeline import FakeLlm

    t, o = kb["t"], kb["owner"]
    col = collection(o, t, "Preview KB")["id"]
    paste(o, t, col, "Visit policy", "Water test visits are free and take 20 minutes.")
    work()
    cfg = copy.deepcopy(GOOD)
    cfg["knowledge"] = {"collection_ids": [col]}
    agent = ready_agent(o, t, cfg)
    p = o.post(
        a(t, f"/{agent['id']}/preview"),
        json={"message": "Is the water test visit free?"},
        headers=csrf(o),
    ).json()
    assert p["generated"] is False and "ANTHROPIC_API_KEY" in p["note"]
    assert p["side_effects"] == "none" and p["tools"] == []
    assert p["system_prompt"].index("You are an AI voice assistant") < p["system_prompt"].index(
        "## Identity"
    )
    assert p["evidence"] and p["evidence"][0]["title"] == "Visit policy"
    assert p["user_turn"].startswith("<evidence>")

    # An empty key in .env (ANTHROPIC_API_KEY=) counts as unset, not a 500.
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    get_settings.cache_clear()
    p = o.post(a(t, f"/{agent['id']}/preview"), json={"message": "x"}, headers=csrf(o))
    assert p.status_code == 200 and "ANTHROPIC_API_KEY is not set" in p.json()["note"]

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    get_settings.cache_clear()
    fake = FakeLlm([["Haan, visit bilkul free hai."]])

    class FakeClaude:
        def __init__(self, *a: Any, **kw: Any) -> None:
            pass

        async def start(self, request: Any) -> Any:
            return await fake.start(request)

    monkeypatch.setattr(claude, "ClaudeLlm", FakeClaude)
    p = o.post(
        a(t, f"/{agent['id']}/preview"),
        json={
            "message": "Visit free hai?",
            "history": [{"role": "caller", "text": "Hello"}, {"role": "agent", "text": "Namaste!"}],
        },
        headers=csrf(o),
    ).json()
    assert (
        p["generated"] is True
        and p["reply"] == "Haan, visit bilkul free hai."
        and "nothing was sent or saved" in p["note"]
    )
    assert [m.role for m in fake.requests[0].messages] == ["user", "assistant", "user"]
    for table in ("telephony_calls", "voice_sessions", "voice_turns"):
        assert db_session.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0, table  # noqa: S608
    assert (
        kb["agent"]
        .post(a(t, f"/{agent['id']}/preview"), json={"message": "x"}, headers=csrf(kb["agent"]))
        .status_code
        == 403
    )
    get_settings.cache_clear()
