"""Control Center API (spec §19.1-19.3, §19.5): metric correctness against source
records, time-zone handling, tenant isolation, permissions, truthful health."""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.dashboard_service import period_for
from tests.auth_helpers import csrf, invite_and_accept, signed_in, workspace_id

pytestmark = pytest.mark.db


def _kpi(body: dict, key: str) -> dict:  # type: ignore[type-arg]
    return next(k for k in body["kpis"] if k["key"] == key)


def _insert_event(
    db: Session, tenant_id: str, at: datetime, event_type: str = "tenant.updated"
) -> None:
    db.execute(
        text(
            "INSERT INTO tenant_audit_events (tenant_id, event_type, created_at, metadata) "
            "VALUES (:t, :e, :at, '{}'::jsonb)"
        ),
        {"t": tenant_id, "e": event_type, "at": at},
    )
    db.commit()


# ------------------------------------------------------------------ periods (pure)


def test_period_is_calendar_aligned_in_workspace_timezone() -> None:
    kolkata = ZoneInfo("Asia/Kolkata")
    now = datetime(2026, 11, 30, 3, 0, tzinfo=UTC)  # 08:30 in Kolkata
    p = period_for(kolkata, "today", now)
    assert p.start == datetime(2026, 11, 29, 18, 30, tzinfo=UTC)  # local midnight
    assert p.end == now and p.granularity == "hour"
    assert p.previous_end == p.start and p.previous_start == p.start - (now - p.start)
    week = period_for(kolkata, "7d", now)
    assert week.start == datetime(2026, 11, 23, 18, 30, tzinfo=UTC) and week.granularity == "day"
    month = period_for(ZoneInfo("UTC"), "30d", now)
    assert month.start == datetime(2026, 11, 1, tzinfo=UTC)


# ------------------------------------------------------------------ KPIs


def test_kpis_match_source_records_and_never_invent_call_data(
    auth_env: str, db_session: Session
) -> None:
    from app.main import create_app

    app = create_app()
    with (
        TestClient(app, client=("203.0.113.150", 1)) as owner,
        TestClient(app, client=("203.0.113.151", 1)) as mate,
    ):
        signed_in(owner, "dash-owner@example.com")
        signed_in(mate, "dash-mate@example.com")
        t = workspace_id(owner, "Dash Co", "dash-co")
        invite_and_accept(owner, mate, t, "dash-mate@example.com", "agent")
        owner.post(
            f"/api/v1/tenants/{t}/invitations",
            json={"email": "later@example.com", "role": "viewer"},
            headers=csrf(owner),
        )
        # A backdated event outside today's window but inside 7 days.
        _insert_event(db_session, t, datetime.now(UTC) - timedelta(days=3))

        today = owner.get(f"/api/v1/tenants/{t}/dashboard/overview?range=today")
        assert today.status_code == 200, today.text
        body = today.json()
        assert body["period"]["timezone"] == "Asia/Kolkata" and body["definitions_version"]
        assert _kpi(body, "members_active")["value"] == 2
        assert _kpi(body, "members_joined")["value"] == 2
        assert _kpi(body, "invitations_pending")["value"] == 1
        # Source: tenant.created + 2 x member.invited + invitation.accepted = 4 today.
        expected_today = db_session.execute(
            text(
                "SELECT count(*) FROM tenant_audit_events WHERE tenant_id = :t AND created_at >= :s"
            ),
            {"t": t, "s": body["period"]["start"]},
        ).scalar()
        assert _kpi(body, "workspace_activity")["value"] == expected_today == 4
        week = owner.get(f"/api/v1/tenants/{t}/dashboard/overview?range=7d").json()
        assert _kpi(week, "workspace_activity")["value"] == 5

        # Call KPIs are real counts from telephony_calls (none placed here → 0, not invented).
        for key in ("calls_initiated", "calls_connected", "leads_interested"):
            assert _kpi(body, key)["status"] == "ok" and _kpi(body, key)["value"] == 0
        for key in ("appointments_booked", "call_cost"):
            k = _kpi(body, key)
            # Not tracked by any module yet: unavailable with the reason, no fake phase promise.
            assert k["status"] == "unavailable" and k["value"] is None
            assert k["available_in_phase"] is None and k["definition"].startswith("Not tracked yet")
        assert all(k["definition"] and k["source"] for k in body["kpis"])

        # Restricted metrics for roles without the underlying permission.
        agent_view = mate.get(f"/api/v1/tenants/{t}/dashboard/overview").json()
        assert _kpi(agent_view, "invitations_pending")["status"] == "restricted"
        assert _kpi(agent_view, "invitations_pending")["value"] is None
        assert _kpi(agent_view, "calls_initiated")["status"] == "restricted"
        assert _kpi(agent_view, "members_active")["value"] == 2  # agents may read members

        assert owner.get(f"/api/v1/tenants/{t}/dashboard/overview?range=year").status_code == 422


def test_trend_uses_previous_window(auth_client: TestClient, db_session: Session) -> None:
    signed_in(auth_client, "trend@example.com")
    t = workspace_id(auth_client, "Trend Co", "trend-co")
    db_session.execute(
        text(
            "UPDATE tenants SET settings = jsonb_set(settings, '{timezone}', '\"UTC\"') "
            "WHERE id = :t"
        ),
        {"t": t},
    )
    db_session.commit()
    week = auth_client.get(f"/api/v1/tenants/{t}/dashboard/overview?range=7d").json()
    start = datetime.fromisoformat(week["period"]["start"])
    for days in (1, 2, 3):  # three events in the previous 7-day window
        _insert_event(db_session, t, start - timedelta(days=days))
    week = auth_client.get(f"/api/v1/tenants/{t}/dashboard/overview?range=7d").json()
    k = _kpi(week, "workspace_activity")
    assert k["value"] == 1 and k["previous_value"] == 3


def test_chart_buckets_in_workspace_timezone(auth_client: TestClient, db_session: Session) -> None:
    signed_in(auth_client, "chart@example.com")
    t = workspace_id(auth_client, "Chart Co", "chart-co")  # default zone Asia/Kolkata (UTC+5:30)
    db_session.execute(text("DELETE FROM tenant_audit_events WHERE tenant_id = :t"), {"t": t})
    db_session.commit()
    zone = ZoneInfo("Asia/Kolkata")
    local_today = datetime.now(zone).replace(hour=0, minute=0, second=0, microsecond=0)
    # Just after local midnight is still "yesterday" in UTC — must land in TODAY's bucket.
    # (Never in the future: the chart window ends at "now", and this may run at 00:05.)
    after_midnight = min(timedelta(minutes=10), (datetime.now(zone) - local_today) / 2)
    _insert_event(db_session, t, (local_today + after_midnight).astimezone(UTC))
    _insert_event(
        db_session, t, (local_today - timedelta(minutes=10)).astimezone(UTC)
    )  # yesterday 23:50
    res = auth_client.get(f"/api/v1/tenants/{t}/dashboard/chart?range=7d").json()
    assert res["available"] is True and len(res["buckets"]) == 7
    last, prev = res["buckets"][-1], res["buckets"][-2]
    assert datetime.fromisoformat(last["start"]) == local_today.astimezone(UTC)
    assert last["count"] == 1 and prev["count"] == 1 and res["total"] == 2
    today = auth_client.get(f"/api/v1/tenants/{t}/dashboard/chart?range=today").json()
    assert today["period"]["granularity"] == "hour" and today["buckets"][0]["count"] == 1
    calls = auth_client.get(f"/api/v1/tenants/{t}/dashboard/chart?series=calls").json()
    assert calls["available"] is True and calls["total"] == 0  # real (empty) call series
    assert len(calls["buckets"]) == len(res["buckets"])


# ------------------------------------------------------------------ activity feed


def test_activity_feed_is_safe_ordered_and_paginated(auth_env: str) -> None:
    from app.main import create_app

    app = create_app()
    with (
        TestClient(app, client=("203.0.113.160", 1)) as owner,
        TestClient(app, client=("203.0.113.161", 1)) as viewer,
        TestClient(app, client=("203.0.113.162", 1)) as agent,
    ):
        signed_in(owner, "feed-owner@example.com")
        signed_in(viewer, "feed-viewer@example.com")
        signed_in(agent, "feed-agent@example.com")
        t = workspace_id(owner, "Feed Co", "feed-co")
        invite_and_accept(owner, viewer, t, "feed-viewer@example.com", "viewer")
        aid = invite_and_accept(owner, agent, t, "feed-agent@example.com", "agent")
        owner.patch(
            f"/api/v1/tenants/{t}/members/{aid}", json={"role": "manager"}, headers=csrf(owner)
        )

        items = owner.get(f"/api/v1/tenants/{t}/dashboard/activity").json()["items"]
        titles = [i["title"] for i in items]
        assert titles[0] == "Test User's role changed" and items[0]["detail"] == "agent → manager"
        assert "Workspace created" in titles and "Test User joined the workspace" in titles
        stamps = [i["created_at"] for i in items]
        assert stamps == sorted(stamps, reverse=True)
        blob = str(items)
        assert (
            "member.invited" not in blob and "@example.com" not in blob
        )  # invites stay in the audit log

        # Viewers (no members.read) don't see membership administration events.
        viewer_types = {
            i["event_type"]
            for i in viewer.get(f"/api/v1/tenants/{t}/dashboard/activity").json()["items"]
        }
        assert "member.role_changed" not in viewer_types and "tenant.created" in viewer_types

        page = owner.get(f"/api/v1/tenants/{t}/dashboard/activity?limit=2").json()
        assert len(page["items"]) == 2 and page["next_before"]
        rest = owner.get(
            f"/api/v1/tenants/{t}/dashboard/activity",
            params={"before": page["next_before"], "limit": 50},
        ).json()
        assert not {i["id"] for i in page["items"]} & {i["id"] for i in rest["items"]}


# ------------------------------------------------------------------ isolation & access


def test_dashboard_is_tenant_isolated(auth_env: str) -> None:
    from app.main import create_app

    app = create_app()
    with (
        TestClient(app, client=("203.0.113.170", 1)) as a,
        TestClient(app, client=("203.0.113.171", 1)) as b,
    ):
        signed_in(a, "iso-a@example.com")
        signed_in(b, "iso-b@example.com")
        ta = workspace_id(a, "Iso A", "iso-a")
        tb = workspace_id(b, "Iso B", "iso-b")
        for _ in range(3):
            a.patch(f"/api/v1/tenants/{ta}", json={"timezone": "UTC"}, headers=csrf(a))
            a.patch(f"/api/v1/tenants/{ta}", json={"timezone": "Asia/Dubai"}, headers=csrf(a))
        for path in ("overview", "chart", "system-health", "activity", "live-calls", "campaigns"):
            res = b.get(f"/api/v1/tenants/{ta}/dashboard/{path}")
            assert res.status_code == 404 and res.json()["error"]["code"] == "tenant_not_found", (
                path
            )
        b_overview = b.get(f"/api/v1/tenants/{tb}/dashboard/overview").json()
        assert _kpi(b_overview, "workspace_activity")["value"] == 1  # only B's tenant.created
        b_feed = b.get(f"/api/v1/tenants/{tb}/dashboard/activity").json()["items"]
        assert [i["event_type"] for i in b_feed] == ["tenant.created"]
        assert a.get(f"/api/v1/tenants/{uuid.uuid4()}/dashboard/overview").status_code == 404
    with TestClient(app) as anon:
        assert anon.get(f"/api/v1/tenants/{ta}/dashboard/overview").status_code == 401


def test_suspended_workspace_dashboard_is_blocked(
    auth_client: TestClient, db_session: Session
) -> None:
    signed_in(auth_client, "susp@example.com")
    t = workspace_id(auth_client, "Paused Co", "paused-co")
    db_session.execute(text("UPDATE tenants SET status = 'suspended' WHERE id = :t"), {"t": t})
    db_session.commit()
    res = auth_client.get(f"/api/v1/tenants/{t}/dashboard/overview")
    assert res.status_code == 403 and res.json()["error"]["code"] == "tenant_suspended"


# ------------------------------------------------------------------ system health


def test_system_health_is_truthful_and_safe(auth_client: TestClient) -> None:
    signed_in(auth_client, "health@example.com")
    t = workspace_id(auth_client, "Health Co", "health-co")
    body = auth_client.get(f"/api/v1/tenants/{t}/dashboard/system-health").json()
    items = {i["key"]: i for i in body["items"]}
    assert items["api"]["status"] == "operational"
    assert (
        items["database"]["status"] in ("operational", "degraded")
        and items["database"]["checked_at"]
    )
    assert items["data_isolation"]["status"] == "operational"
    assert items["email"]["status"] == "operational"  # memory backend in tests
    assert items["telephony"]["status"] == "not_configured"  # this workspace has no provider
    # AI engine rows come from real server configuration, never a roadmap placeholder:
    # no provider keys in tests, so each says what is missing.
    for key in ("voice_engine", "speech_to_text", "text_to_speech", "ai_brain"):
        assert items[key]["status"] == "not_configured" and items[key]["checked_at"] is None
        assert items[key]["available_in_phase"] is None
    assert "Speech-to-text" in items["voice_engine"]["detail"]
    assert "realtime" not in items
    # Call queue & workers mirrors the background worker heartbeat.
    assert items["call_queue"]["status"] in ("operational", "unknown", "offline")
    assert body["overall"] in ("operational", "unknown", "offline")
    blob = str(body).lower()
    for secret in ("5440", "localhost", "postgres", "kvl_app", "password", "mailpit", "1025"):
        assert secret not in blob


def test_health_status_mapping(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.db.session import DatabaseCheck
    from app.services import dashboard_service as svc

    # Isolate from the machine's real SMTP reachability (covered by the SMTP test below).
    ok_email = svc.HealthItem("email", "Email", "operational", "ok", "stub", None)
    monkeypatch.setattr(svc, "_email_health", lambda: ok_email)
    monkeypatch.setattr(
        svc, "check_database", lambda: DatabaseCheck(False, None, None, "OperationalError")
    )
    items = {i.key: i for i in svc.system_health()}
    assert items["database"].status == "offline" and items["data_isolation"].status == "unknown"
    assert svc.overall_status(list(items.values())) == "offline"
    monkeypatch.setattr(
        svc, "check_database", lambda: DatabaseCheck(True, 900.0, "0003", None, rls_enforced=True)
    )
    items = {i.key: i for i in svc.system_health()}
    assert items["database"].status == "degraded"
    assert svc.overall_status(list(items.values())) == "degraded"


def test_smtp_health_is_cached_and_hides_host(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings
    from app.services import dashboard_service as svc

    monkeypatch.setenv("EMAIL_BACKEND", "smtp")
    monkeypatch.setenv("SMTP_HOST", "127.0.0.1")
    monkeypatch.setenv("SMTP_PORT", "1")  # closed port → offline
    get_settings.cache_clear()
    svc._smtp_cache.clear()
    first = svc._email_health()
    assert first.status == "offline" and "127.0.0.1" not in first.detail
    started = time.monotonic()
    again = svc._email_health()
    assert again.checked_at == first.checked_at and time.monotonic() - started < 0.05  # cached
    svc._smtp_cache.clear()


def test_unavailable_widgets_are_truthful(auth_client: TestClient) -> None:
    signed_in(auth_client, "widgets@example.com")
    t = workspace_id(auth_client, "Widget Co", "widget-co")
    live = auth_client.get(f"/api/v1/tenants/{t}/dashboard/live-calls").json()
    assert (
        live["available"] is True and live["status"] == "ok" and live["items"] == []
    )  # real, none active
    camp = auth_client.get(f"/api/v1/tenants/{t}/dashboard/campaigns").json()
    assert camp["available"] is False and camp["items"] == [] and camp["available_in_phase"] == 13


def test_overview_is_fast(auth_client: TestClient) -> None:
    """Performance budget on a local DB: the aggregation must stay well under 300 ms."""
    signed_in(auth_client, "perf@example.com")
    t = workspace_id(auth_client, "Perf Co", "perf-co")
    auth_client.get(f"/api/v1/tenants/{t}/dashboard/overview")  # warm up
    timings = []
    for _ in range(5):
        started = time.perf_counter()
        assert (
            auth_client.get(f"/api/v1/tenants/{t}/dashboard/overview?range=30d").status_code == 200
        )
        timings.append(time.perf_counter() - started)
    assert sorted(timings)[2] < 0.3


def test_engine_health_reflects_keys_checks_and_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import UTC, datetime

    from app.services import dashboard_service as svc
    from app.services.voice import runtime

    now = datetime.now(UTC)
    comp = {"provider": "deepgram", "model": "nova-3", "configured": True, "verified": False}
    status = {"ready": True, "components": {"stt": comp, "llm": comp, "tts": comp}}
    monkeypatch.setattr(runtime, "engine_status", lambda _p="elevenlabs": status)
    monkeypatch.setattr(
        svc,
        "_worker_item",
        lambda n: svc.HealthItem(
            "call_queue", "Call queue & workers", "operational", "ok", "hb", n
        ),
    )
    items = {i.key: i for i in svc.engine_health(now)}
    assert items["speech_to_text"].status == "unknown"  # key set, not verified: never green
    assert items["voice_engine"].status == "unknown"

    verified = {**comp, "verified": True}
    status["components"] = {"stt": verified, "llm": verified, "tts": verified}
    items = {i.key: i for i in svc.engine_health(now)}
    assert items["voice_engine"].status == "operational"
    assert "verified" in items["ai_brain"].detail
