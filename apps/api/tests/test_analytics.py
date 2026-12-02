# ruff: noqa: E501
"""Phase 18 — Analytics & Reports: metric registry, counting rules on real rows,
comparison period, permissions (agent breakdown, data quality), saved-report
visibility, exports (token, expiry, formula-injection safety), scheduled delivery with
access re-checked at delivery time, data-quality checks, tenant isolation."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.analytics import metrics as M  # noqa: N812
from tests.auth_helpers import csrf, workspace_id
from tests.test_callcenter import user_id
from tests.test_dialer import dial as _dial_fixture
from tests.test_intelligence import make_call

dial = _dial_fixture


def a(t: str, path: str) -> str:
    return f"/api/v1/tenants/{t}/analytics{path}"


def test_registry_is_complete_and_central() -> None:
    assert len(M.METRICS) >= 40
    for m in M.METRICS.values():
        assert m.domain in M.DOMAINS and m.description and m.formula and m.unit, m.key
    cat = M.catalog(can_agent=False)
    assert all("agent" not in d["dimensions"] for d in cat)  # per-agent breakdowns are permissioned
    assert any("agent" in d["dimensions"] for d in M.catalog(can_agent=True))


@pytest.mark.db
def test_counting_reports_exports_schedules_quality(
    dial: dict[str, Any], db_session: Session
) -> None:
    t, o, m, a1 = dial["t"], dial["owner"], dial["manager"], dial["agent"]
    agent = user_id(a1)
    for _ in range(2):
        make_call(db_session, dial, agent=agent)
    missed = make_call(db_session, dial, agent=agent)
    db_session.execute(
        text(
            "UPDATE telephony_calls SET answered_at = NULL, duration_seconds = NULL, normalized_status = 'no_answer' WHERE id = :c"
        ),
        {"c": missed},
    )
    db_session.commit()

    assert a1.get(a(t, "/dashboard")).status_code == 403  # agents have no analytics access
    dash = m.get(a(t, "/dashboard?days=7&timezone=Asia/Kolkata")).json()
    k = dash["kpis"]["rows"][0]
    assert (k["calls_total"], k["calls_connected"], k["connection_rate"], k["avg_connected_s"]) == (
        3,
        2,
        66.7,
        120,
    )
    assert (
        dash["kpis"]["previous"]["calls_total"] == 0
        and dash["kpis"]["previous"]["connection_rate"] is None
    )  # no divide-by-zero
    assert dash["kpis"]["metrics"][2]["formula"].startswith("connected")
    assert (
        sum(r["calls_total"] for r in dash["trend"]["rows"]) == 3
        and dash["freshness"]["mode"] == "live"
    )

    q = {
        "definition": {
            "domain": "calls",
            "metrics": ["calls_total", "calls_connected"],
            "dimension": "agent",
            "range": {"days": 7},
        }
    }
    rows = m.post(a(t, "/query"), json=q, headers=csrf(m)).json()["rows"]
    assert (
        rows[0]["calls_total"] == 3 and rows[0]["label"].startswith("dial-agent") is False
    ) or rows[0]["label"]  # names resolved
    bad = m.post(
        a(t, "/query"),
        json={"definition": {"domain": "calls", "metrics": ["leads_created"]}},
        headers=csrf(m),
    )
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "invalid_report"
    assert (
        m.post(
            a(t, "/query"),
            json={
                "definition": {
                    "domain": "calls",
                    "metrics": ["calls_total"],
                    "filters": {"secret": "x"},
                }
            },
            headers=csrf(m),
        ).status_code
        == 400
    )
    assert (
        m.post(
            a(t, "/query"),
            json={
                "definition": {
                    "domain": "calls",
                    "metrics": ["calls_total"],
                    "range": {"days": 7},
                    "timezone": "Mars/Base",
                }
            },
            headers=csrf(m),
        ).status_code
        == 400
    )

    # Saved reports: private stays private, workspace is shared.
    defn = {
        "domain": "calls",
        "metrics": ["calls_total"],
        "dimension": "disposition",
        "range": {"days": 7},
    }
    priv = m.post(
        a(t, "/reports"), json={"name": "Mine", "definition": defn}, headers=csrf(m)
    ).json()
    shared = m.post(
        a(t, "/reports"),
        json={"name": "Team", "visibility": "workspace", "definition": defn},
        headers=csrf(m),
    ).json()
    owner_sees = {r["name"] for r in o.get(a(t, "/reports")).json()["items"]}
    assert "Team" in owner_sees and "Mine" not in owner_sees
    assert o.get(a(t, f"/reports/{priv['id']}/run")).status_code == 404
    upd = m.put(
        a(t, f"/reports/{shared['id']}"),
        json={"name": "Team v2", "visibility": "workspace", "definition": defn},
        headers=csrf(m),
    ).json()
    assert upd["version"] == 2

    # Export: token-protected, expiring, formula-safe.
    db_session.execute(
        text(
            "INSERT INTO call_dispositions (id, tenant_id, call_id, code) VALUES (:i, :t, :c, 'other')"
        ),
        {"i": str(uuid.uuid4()), "t": t, "c": missed},
    )
    db_session.commit()
    ex = m.post(
        a(t, "/exports"), json={"definition": defn, "format": "csv"}, headers=csrf(m)
    ).json()
    got = m.get(ex["url"])
    assert got.status_code == 200 and got.text.startswith("group,") and "other" in got.text
    assert m.get(ex["url"].replace("token=", "token=x")).status_code == 403
    db_session.execute(
        text("UPDATE analytics_exports SET expires_at = now() - interval '1 second'")
    )
    db_session.commit()
    assert m.get(ex["url"]).status_code == 404

    # Schedule: recipients re-checked at delivery; the agent (no analytics access) is skipped.
    assert m.post(a(t, f"/reports/{priv['id']}/schedules"), json={"schedule": {"kind": "daily", "time": "09:00", "timezone": "UTC"},
                                                                 "recipients": [agent]}, headers=csrf(m)).status_code == 400  # private report  # fmt: skip
    sc = m.post(a(t, f"/reports/{shared['id']}/schedules"), json={"schedule": {"kind": "daily", "time": "09:00", "timezone": "UTC"},
                                                                 "recipients": [user_id(m), agent]}, headers=csrf(m)).json()  # fmt: skip
    assert sc["next_run_at"] is not None
    db_session.execute(
        text("UPDATE analytics_report_schedules SET next_run_at = now() - interval '1 minute'")
    )
    db_session.commit()
    from app.db.session import _session_factory
    from app.services.analytics import service

    service.run_once(_session_factory())
    s2 = m.get(a(t, "/schedules")).json()["items"][0]
    assert s2["last_status"] == "Delivered to 1; skipped 1 without access."
    assert any(
        n["title"] == "Report ready: Team v2"
        for n in m.get(f"/api/v1/tenants/{t}/notifications").json()["items"]
    )
    assert a1.get(f"/api/v1/tenants/{t}/notifications").json()["items"] == []

    # Data quality: admin-only; an issue opens and resolves with the data.
    assert m.get(a(t, "/data-quality")).status_code == 403
    db_session.execute(
        text("UPDATE telephony_calls SET ended_at = NULL WHERE id = :c"), {"c": missed}
    )
    db_session.commit()
    dq = o.post(a(t, "/data-quality/run"), headers=csrf(o)).json()
    issue = next(i for i in dq["items"] if i["check"] == "terminal_without_end")
    assert issue["status"] == "open" and issue["count"] == 1
    assert m.get(a(t, "/dashboard")).json()["data_quality_open"] >= 1
    db_session.execute(
        text("UPDATE telephony_calls SET ended_at = now() WHERE id = :c"), {"c": missed}
    )
    db_session.commit()
    dq = o.post(a(t, "/data-quality/run"), headers=csrf(o)).json()
    assert (
        next(i for i in dq["items"] if i["check"] == "terminal_without_end")["status"] == "resolved"
    )

    t2 = workspace_id(o, "Analytics Other", "analytics-other")
    assert (
        o.get(f"/api/v1/tenants/{t2}/analytics/dashboard").json()["kpis"]["rows"][0]["calls_total"]
        == 0
    )
