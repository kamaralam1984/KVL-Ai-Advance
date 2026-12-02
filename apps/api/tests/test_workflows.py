# ruff: noqa: E501
"""Phase 17 — Workflow Automation. Outbound HTTP uses httpx.MockTransport; no network.

Covers: condition engine (tri-state, operators), graph validation (paths, loops, missing
context, sensitive actions), DST-aware schedules, SSRF guard, templates; end-to-end:
CRM event → filter → condition → real CRM action + in-app notification, idempotent event
processing, loop protection, draft conflicts, immutable versions + rollback, test mode
without side effects, delay → approval (no self-approval) → signed HTTP action with
retry/backoff → dead letter → replay, ambiguous timeout → needs attention, signed inbound
webhooks (bad/stale signature, duplicate event id), schedules, cancel, permissions and
tenant isolation."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.workflows import actions, conditions, definition, schedule, ssrf
from tests.auth_helpers import csrf, workspace_id
from tests.test_callcenter import user_id
from tests.test_dialer import dial as _dial_fixture

dial = _dial_fixture
HOOK_HOST = "hooks.example.test"


def w(t: str, path: str) -> str:
    return f"/api/v1/tenants/{t}{path}"


def tick(n: int = 1) -> None:
    from app.db.session import _session_factory
    from app.services.workflows import engine

    for _ in range(n):
        engine.run_once(_session_factory())


# ------------------------------------------------------------------ unit


def test_conditions_are_tri_state_and_safe() -> None:
    ctx = {
        "record": {
            "status": "new",
            "tags": ["vip"],
            "score": 42,
            "at": "2026-12-01T10:00:00Z",
            "flag": True,
        }
    }
    ev = conditions.evaluate
    assert ev(ctx, {"field": "record.status", "op": "equals", "value": "NEW"})[0] == "true"
    assert (
        ev(ctx, {"field": "record.city", "op": "equals", "value": "x"})[0] == "missing"
    )  # never silently false
    assert ev(ctx, {"field": "record.city", "op": "empty"})[0] == "true"
    assert (
        ev(
            ctx,
            {
                "all": [
                    {"field": "record.score", "op": "gt", "value": 40},
                    {"field": "record.tags", "op": "count_lt", "value": 2},
                ]
            },
        )[0]
        == "true"
    )
    assert (
        ev(
            ctx,
            {
                "any": [
                    {"field": "record.score", "op": "lt", "value": 1},
                    {"field": "record.nope", "op": "equals", "value": 1},
                ]
            },
        )[0]
        == "missing"
    )
    assert ev(ctx, {"not": {"field": "record.flag", "op": "is_true"}})[0] == "false"
    assert (
        ev(ctx, {"field": "record.at", "op": "before", "value": "2026-12-02T00:00:00Z"})[0]
        == "true"
    )
    assert (
        ev(ctx, {"field": "record.status", "op": "gt", "value": 3})[0] == "missing"
    )  # not a number
    assert (
        ev(ctx, {"field": "record.status", "op": "__import__", "value": 1})[0] == "missing"
    )  # unknown operator
    assert conditions.validate({"all": []}) == ["condition: needs at least one rule"]
    assert (
        actions.render("Hi {{record.status}} {{record.tags}} {{record.missing}}!", ctx)
        == "Hi new vip !"
    )


def _graph(**over: Any) -> dict[str, Any]:
    g = {"trigger": {"type": "event", "event": "lead.created"}, "start": "c1", "nodes": [
        {"key": "c1", "type": "condition", "condition": {"field": "record.has_phone", "op": "is_true"}, "next": {"true": "a1", "false": "end"}},
        {"key": "a1", "type": "action", "action": "crm.add_tag", "config": {"tag": "Hot"}, "next": {"default": "end"}},
        {"key": "end", "type": "end"}]}  # fmt: skip
    return {**g, **over}


def test_graph_validation() -> None:
    assert definition.validate(_graph())["errors"] == []
    assert "missing data follows" in definition.validate(_graph())["warnings"][0]
    loop = _graph(nodes=[{"key": "a", "type": "delay", "minutes": 5, "next": {"default": "b"}},
                         {"key": "b", "type": "delay", "minutes": 5, "next": {"default": "a"}}, {"key": "end", "type": "end"}], start="a")  # fmt: skip
    assert any("loop" in e for e in definition.validate(loop)["errors"])
    g = _graph()
    g["nodes"][0]["next"] = {"true": "a1"}
    assert any("“false” path" in e for e in definition.validate(g)["errors"])
    call_ctx = _graph(nodes=[{"key": "a1", "type": "action", "action": "callcenter.create_follow_up", "config": {"in_hours": 2, "note": "x"},
                              "next": {"default": "end"}}, {"key": "end", "type": "end"}], start="a1")  # fmt: skip
    assert any("needs a call id" in e for e in definition.validate(call_ctx)["errors"])
    sens = _graph(trigger={"type": "manual"}, start="a1", nodes=[{"key": "a1", "type": "action", "action": "http.post", "config": {"endpoint_id": str(uuid.uuid4())},
                                                                 "next": {"default": "end"}}, {"key": "end", "type": "end"}])  # fmt: skip
    assert definition.validate(sens)["sensitive"] and not definition.validate(sens)["errors"]
    assert any("from the catalog" in e for e in definition.validate(_graph(nodes=[{"key": "a1", "type": "action", "action": "shell.exec", "next": {"default": "end"}},
                                                                                  {"key": "end", "type": "end"}], start="a1"))["errors"])  # fmt: skip


def test_schedule_dst_and_ssrf() -> None:
    s = {"kind": "daily", "time": "09:00", "timezone": "America/New_York"}
    runs = schedule.preview(s, datetime(2026, 3, 7, 12, tzinfo=UTC), 3)
    assert [r.hour for r in runs] == [14, 13, 13]  # 09:00 local across the DST change
    assert (
        schedule.next_run(
            {"kind": "once", "time": "09:00", "date": "2020-01-01", "timezone": "UTC"},
            datetime.now(UTC),
        )
        is None
    )
    assert schedule.validate({"kind": "daily", "time": "25:00", "timezone": "Mars/Base"}) == [
        "Choose a valid time zone.",
        "Time must be HH:MM.",
    ]
    assert ssrf.check("http://example.com/x") == "Only https:// endpoints are allowed."
    assert (
        ssrf.check("https://localhost/x") is not None
        and ssrf.check("https://10.0.0.5/x") is not None
    )
    assert ssrf.check("https://169.254.169.254/latest/meta-data") is not None
    assert ssrf.check("https://user:pw@example.com/") == "Do not put credentials in the URL."


# ------------------------------------------------------------------ end to end (DB)


def make_wf(cli: Any, t: str, name: str, draft: dict[str, Any]) -> dict[str, Any]:
    res = cli.post(w(t, "/workflows"), json={"name": name, "draft": draft}, headers=csrf(cli))
    assert res.status_code == 201, res.text
    return res.json()


def publish(cli: Any, t: str, wf: dict[str, Any], **kw: Any) -> Any:
    return cli.post(
        w(t, f"/workflows/{wf['id']}/publish"),
        json={"revision": wf["draft_revision"], **kw},
        headers=csrf(cli),
    )


@pytest.mark.db
def test_crm_event_flow_idempotency_loops_and_versions(
    dial: dict[str, Any], db_session: Session
) -> None:
    t, o, m = dial["t"], dial["owner"], dial["manager"]
    o.post(f"/api/v1/tenants/{t}/crm/tags", json={"name": "Hot"}, headers=csrf(o))
    draft = _graph(
        trigger={
            "type": "event",
            "event": "lead.created",
            "filter": {"field": "record.source", "op": "equals", "value": "website"},
        }
    )
    draft["nodes"][1]["next"] = {"default": "n1"}
    draft["nodes"].insert(2, {"key": "n1", "type": "action", "action": "notify.in_app", "next": {"default": "end"},
                              "config": {"recipient": {"type": "user", "user_id": user_id(m)}, "title": "New web lead ({{record.status}})", "body": "Tagged hot."}})  # fmt: skip
    wf = make_wf(m, t, "Tag web leads", draft)
    stale = m.put(
        w(t, f"/workflows/{wf['id']}/draft"),
        json={"draft": draft, "revision": wf["draft_revision"] + 5},
        headers=csrf(m),
    )
    assert stale.status_code == 409  # optimistic concurrency
    pub = publish(m, t, wf)
    assert pub.status_code == 200 and pub.json()["published_version"]["number"] == 1, pub.text

    # Test mode: walks the graph, performs nothing.
    tr = m.post(
        w(t, f"/workflows/{wf['id']}/test"),
        json={
            "payload": {
                "source": "website",
                "has_phone": True,
                "status": "new",
                "lead_id": str(uuid.uuid4()),
            }
        },
        headers=csrf(m),
    ).json()
    assert [s["result"] for s in tr["trace"]] == ["true", "would run", "would run", "end"]
    assert (
        m.post(
            w(t, f"/workflows/{wf['id']}/test"),
            json={"payload": {"source": "manual"}},
            headers=csrf(m),
        ).json()["matched"]
        is False
    )

    lead = o.post(
        f"/api/v1/tenants/{t}/crm/leads",
        json={"first_name": "Web", "phone": "+14155550111", "source": "website"},
        headers=csrf(o),
    ).json()
    o.post(
        f"/api/v1/tenants/{t}/crm/leads",
        json={"first_name": "Walk-in", "phone": "+14155550112", "source": "manual"},
        headers=csrf(o),
    )
    tick(2)
    ex = m.get(w(t, f"/workflow-executions?workflow_id={wf['id']}")).json()
    assert ex["total"] == 1 and ex["items"][0]["status"] == "completed", (
        ex
    )  # only the website lead matched the filter
    d = m.get(w(t, f"/workflow-executions/{ex['items'][0]['id']}")).json()
    assert [(s["node_key"], s["status"]) for s in d["steps"]] == [
        ("c1", "completed"),
        ("a1", "completed"),
        ("n1", "completed"),
        ("end", "completed"),
    ]
    assert (
        d["steps"][0]["decision"] == "true"
        and "record.has_phone" in d["steps"][0]["output"]["why"][0]
    )
    tags = (
        db_session.execute(
            text(
                "SELECT t.name FROM lead_tag_assignments a JOIN lead_tags t ON t.id = a.tag_id WHERE a.lead_id = :l"
            ),
            {"l": lead["id"]},
        )
        .scalars()
        .all()
    )
    assert tags == ["Hot"]
    notes = m.get(w(t, "/notifications")).json()
    assert notes["unread"] == 1 and notes["items"][0]["title"] == "New web lead (new)"
    tick(2)  # at-least-once processing never duplicates
    assert m.get(w(t, f"/workflow-executions?workflow_id={wf['id']}")).json()["total"] == 1

    # Rollback: publish an older version as a new immutable version.
    v1 = pub.json()["versions"][0]["id"]
    rb = m.post(
        w(t, f"/workflows/{wf['id']}/publish"), json={"from_version": v1}, headers=csrf(m)
    ).json()
    assert rb["published_version"]["number"] == 2 and len(rb["versions"]) == 2

    # Loop protection: a workflow whose action re-triggers itself stops at depth 3.
    loop = {"trigger": {"type": "event", "event": "lead.updated"}, "start": "a", "nodes": [
        {"key": "a", "type": "action", "action": "crm.set_next_action", "config": {"in_hours": 1, "note": "again"}, "next": {"default": "end"}},
        {"key": "end", "type": "end"}]}  # fmt: skip
    lw = make_wf(m, t, "Loop", loop)
    assert publish(m, t, lw).status_code == 200
    o.patch(
        f"/api/v1/tenants/{t}/crm/leads/{lead['id']}", json={"job_title": "Buyer"}, headers=csrf(o)
    )
    tick(6)
    runs = m.get(w(t, f"/workflow-executions?workflow_id={lw['id']}")).json()["total"]
    assert 1 <= runs <= 3
    assert (
        db_session.execute(
            text("SELECT count(*) FROM workflow_events WHERE status = 'ignored'")
        ).scalar()
        >= 1
    )


@pytest.mark.db
def test_delay_approval_signed_http_retry_replay_and_attention(
    dial: dict[str, Any], db_session: Session
) -> None:
    t, o, m = dial["t"], dial["owner"], dial["manager"]
    ssrf._TEST_ALLOW.add(HOOK_HOST)
    seen: list[httpx.Request] = []
    mode = {"status": 500}

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if mode["status"] == 0:
            raise httpx.ReadTimeout("slow", request=req)
        return httpx.Response(mode["status"], json={})

    actions._TEST_TRANSPORT["http"] = httpx.MockTransport(handler)
    try:
        assert (
            o.post(
                w(t, "/workflow-endpoints"),
                json={"name": "Bad", "url": "http://hooks.example.test/x"},
                headers=csrf(o),
            ).status_code
            == 400
        )
        assert (
            m.post(
                w(t, "/workflow-endpoints"),
                json={"name": "X", "url": f"https://{HOOK_HOST}/x"},
                headers=csrf(m),
            ).status_code
            == 403
        )  # secrets: admin only
        ep = o.post(
            w(t, "/workflow-endpoints"),
            json={"name": "CRM sync", "url": f"https://{HOOK_HOST}/in"},
            headers=csrf(o),
        ).json()
        draft = {"trigger": {"type": "manual"}, "start": "d", "nodes": [
            {"key": "d", "type": "delay", "minutes": 5, "next": {"default": "ap"}},
            {"key": "ap", "type": "approval", "title": "Send {{record.name}} to CRM sync?", "expires_hours": 2, "next": {"approved": "h", "rejected": "end"}},
            {"key": "h", "type": "action", "action": "http.post", "config": {"endpoint_id": ep["id"], "fields": ["record.name", "record.secret_thing"]},
             "next": {"default": "end"}},
            {"key": "end", "type": "end"}]}  # fmt: skip
        wf = make_wf(o, t, "Sync", draft)
        r = publish(o, t, wf)
        assert r.json()["error"]["code"] == "workflow_sensitive_unconfirmed"
        assert publish(o, t, wf, confirm_sensitive=True).status_code == 200
        run = o.post(
            w(t, f"/workflows/{wf['id']}/run"),
            json={"payload": {"name": "Asha"}, "idempotency_key": "run-00001", "reason": "test"},
            headers=csrf(o),
        ).json()
        again = o.post(
            w(t, f"/workflows/{wf['id']}/run"),
            json={"payload": {"name": "Asha"}, "idempotency_key": "run-00001"},
            headers=csrf(o),
        ).json()
        assert again["created"] is False and again["execution"]["id"] == run["execution"]["id"]
        xid = run["execution"]["id"]
        tick()
        ex = o.get(w(t, f"/workflow-executions/{xid}")).json()
        assert ex["status"] == "waiting" and "Delay until" in ex["wait_reason"]
        db_session.execute(
            text("UPDATE workflow_executions SET next_run_at = now() WHERE id = :x"), {"x": xid}
        )
        db_session.execute(
            text(
                "UPDATE workflow_execution_steps SET output_snapshot = jsonb_build_object('resume_at', (now() - interval '1 second')::text) WHERE execution_id = :x AND node_key = 'd'"
            ),
            {"x": xid},
        )
        db_session.commit()
        tick()
        assert o.get(w(t, f"/workflow-executions/{xid}")).json()["status"] == "needs_approval"
        ap = m.get(w(t, "/workflow-approvals")).json()["items"][0]
        assert ap["title"] == "Send Asha to CRM sync?"
        assert (
            o.post(
                w(t, f"/workflow-approvals/{ap['id']}/decide"),
                json={"approve": True},
                headers=csrf(o),
            ).status_code
            == 403
        )  # no self-approval
        assert (
            m.post(
                w(t, f"/workflow-approvals/{ap['id']}/decide"),
                json={"approve": False},
                headers=csrf(m),
            ).status_code
            == 400
        )  # reason needed
        assert (
            m.post(
                w(t, f"/workflow-approvals/{ap['id']}/decide"),
                json={"approve": True},
                headers=csrf(m),
            ).json()["status"]
            == "approved"
        )
        for _ in range(3):  # 500 → retry with backoff → dead letter after 3 attempts
            tick()
            db_session.execute(
                text("UPDATE workflow_executions SET next_run_at = now() WHERE id = :x"), {"x": xid}
            )
            db_session.commit()
        ex = o.get(w(t, f"/workflow-executions/{xid}")).json()
        assert ex["status"] == "dead_letter" and len(seen) == 3
        h = next(s for s in ex["steps"] if s["node_key"] == "h")
        assert h["attempts"] == 3 and h["error_code"] == "endpoint_error"
        # Signed, idempotent, only the configured fields.
        req = seen[-1]
        body = json.loads(req.content)
        assert (
            body["data"] == {"record.name": "Asha", "record.secret_thing": None}
            and req.headers["Idempotency-Key"] == body["idempotency_key"]
        )
        assert req.headers["X-KVL-Signature"].startswith("sha256=")
        mode["status"] = 200
        assert (
            o.post(
                w(t, f"/workflow-executions/{xid}/replay"),
                json={"reason": "endpoint fixed"},
                headers=csrf(o),
            ).status_code
            == 200
        )
        tick()
        assert o.get(w(t, f"/workflow-executions/{xid}")).json()["status"] == "completed"
        # Timeout: the endpoint may have received it → never re-sent automatically.
        mode["status"] = 0
        run2 = o.post(
            w(t, f"/workflows/{wf['id']}/run"),
            json={"payload": {"name": "B"}, "idempotency_key": "run-00002"},
            headers=csrf(o),
        ).json()
        x2 = run2["execution"]["id"]
        db_session.execute(
            text(
                "UPDATE workflow_executions SET context = jsonb_set(context, '{steps}', '{}'), current_node = 'h' WHERE id = :x"
            ),
            {"x": x2},
        )
        db_session.commit()
        n = len(seen)
        tick(2)
        ex2 = o.get(w(t, f"/workflow-executions/{x2}")).json()
        assert ex2["status"] == "needs_attention" and len(seen) == n + 1
        assert (
            o.post(
                w(t, f"/workflow-executions/{x2}/cancel"),
                json={"reason": "handled by hand"},
                headers=csrf(o),
            ).json()["status"]
            == "cancelled"
        )
        met = o.get(w(t, "/workflow-executions/metrics")).json()
        assert met["by_status"].get("completed") == 1 and met["retries"] >= 2
    finally:
        actions._TEST_TRANSPORT["http"] = None
        ssrf._TEST_ALLOW.discard(HOOK_HOST)


@pytest.mark.db
def test_inbound_webhook_schedule_permissions_and_isolation(
    dial: dict[str, Any], db_session: Session
) -> None:
    t, o, m, a1, viewer = dial["t"], dial["owner"], dial["manager"], dial["agent"], dial["viewer"]
    draft = {"trigger": {"type": "webhook", "filter": {"field": "record.kind", "op": "equals", "value": "signup"}}, "start": "n", "nodes": [
        {"key": "n", "type": "action", "action": "notify.in_app", "config": {"recipient": {"type": "permission", "permission": "workflow.approve"},
                                                                              "title": "Signup: {{record.email}}"}, "next": {"default": "end"}},
        {"key": "end", "type": "end"}]}  # fmt: skip
    wf = make_wf(m, t, "Signups", draft)
    assert publish(m, t, wf).status_code == 200
    hook = m.post(w(t, f"/workflows/{wf['id']}/webhook"), headers=csrf(m)).json()
    path, secret = hook["url_path"], hook["secret"]

    def send(
        body: dict[str, Any], *, eid: str, ts: int | None = None, key: str | None = None
    ) -> httpx.Response:
        raw = json.dumps(body).encode()
        stamp = str(ts or int(time.time()))
        sig = (
            "sha256="
            + hmac.new(
                (key or secret).encode(), stamp.encode() + b"." + raw, hashlib.sha256
            ).hexdigest()
        )
        return dial["hook"].post(
            path,
            content=raw,
            headers={
                "Content-Type": "application/json",
                "X-KVL-Timestamp": stamp,
                "X-KVL-Signature": sig,
                "X-KVL-Event-Id": eid,
            },
        )

    assert send({"kind": "signup"}, eid="e1", key="wrong").status_code == 403
    assert (
        send({"kind": "signup"}, eid="e1", ts=int(time.time()) - 3600).status_code == 403
    )  # replay window
    ok = send({"kind": "signup", "email": "a@b.co"}, eid="e1").json()
    assert ok["started"] is True
    assert send({"kind": "signup", "email": "a@b.co"}, eid="e1").json()["duplicate"] is True
    assert send({"kind": "other"}, eid="e2").json()["started"] is False
    assert dial["hook"].post("/api/v1/hooks/workflows/nope", content=b"{}").status_code == 404
    tick()
    assert m.get(w(t, "/notifications")).json()["items"][0]["title"] == "Signup: a@b.co"

    # Schedule: next run stored in UTC; due → one execution; one-off then disabled.
    tomorrow = (datetime.now(UTC) + timedelta(days=1)).date().isoformat()
    sd = {"trigger": {"type": "schedule", "schedule": {"kind": "once", "date": tomorrow, "time": "09:00", "timezone": "Asia/Kolkata"}},
          "start": "end", "nodes": [{"key": "end", "type": "end"}]}  # fmt: skip
    sw = make_wf(m, t, "Morning", sd)
    assert publish(m, t, sw).json()["schedule"]["next_run_at"] is not None
    db_session.execute(
        text(
            "UPDATE workflow_schedules SET next_run_at = now() - interval '1 minute' WHERE workflow_id = :w"
        ),
        {"w": sw["id"]},
    )
    db_session.commit()
    tick(2)
    assert (
        m.get(w(t, f"/workflow-executions?workflow_id={sw['id']}")).json()["items"][0]["status"]
        == "completed"
    )
    assert (
        db_session.execute(
            text("SELECT enabled FROM workflow_schedules WHERE workflow_id = :w"), {"w": sw["id"]}
        ).scalar()
        is False
    )
    pv = m.post(
        w(t, "/workflows/schedule-preview"),
        json={
            "schedule": {"kind": "weekly", "weekdays": ["mon"], "time": "10:00", "timezone": "UTC"}
        },
        headers=csrf(m),
    ).json()
    assert len(pv["next"]) == 5

    # Pause stops new runs; archive cancels active ones.
    assert (
        m.post(w(t, f"/workflows/{wf['id']}/pause"), headers=csrf(m)).json()["status"] == "paused"
    )
    assert send({"kind": "signup"}, eid="e3").json()["accepted"] is False
    # Permissions and isolation.
    assert viewer.get(w(t, "/workflows")).status_code == 403
    assert a1.post(w(t, "/workflows"), json={"name": "x"}, headers=csrf(a1)).status_code == 403
    assert a1.get(w(t, "/workflow-executions")).status_code == 403
    t2 = workspace_id(o, "WF Other", "wf-other")
    assert o.get(w(t2, f"/workflows/{wf['id']}")).status_code == 404
    assert o.get(w(t2, "/workflows")).json()["items"] == []
