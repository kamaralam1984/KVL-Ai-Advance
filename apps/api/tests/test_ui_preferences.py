"""Customizable shell — per-user UI preferences: defaults, save/load round trip, strict
validation, CSRF and auth enforcement, per-user isolation and reset."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.auth_helpers import csrf, signed_in

URL = "/api/v1/me/ui-preferences"

LAYOUT = {
    "version": 1,
    "sidebar": {
        "order": ["crm", "control-center", "dialer"],
        "hidden": ["billing"],
        "pinned": ["crm"],
        "width": 300,
    },
    "topnav": {"order": ["crm", "campaigns"], "hidden": ["reports"]},
    "dashboard": {
        "order": ["health", "kpis"],
        "hidden": ["quick-actions"],
        "sizes": {"machine": "half", "health": "half"},
    },
    "pages": {
        "crm-leads": {"order": ["filters", "leads"], "hidden": ["tips"], "collapsed": ["filters"]},
    },
}


@pytest.mark.db
def test_defaults_then_round_trip_and_reset(auth_client: TestClient) -> None:
    c = auth_client
    signed_in(c, "prefs-owner@example.com")

    first = c.get(URL)
    assert first.status_code == 200
    body = first.json()
    assert body["updated_at"] is None
    empty = {"order": [], "hidden": [], "pinned": [], "width": None}
    assert body["preferences"]["sidebar"] == empty

    saved = c.put(URL, json=LAYOUT, headers=csrf(c))
    assert saved.status_code == 200, saved.text
    assert saved.json()["preferences"] == LAYOUT
    assert saved.json()["updated_at"] is not None

    # Upsert: a second save replaces, never duplicates.
    layout2 = {**LAYOUT, "sidebar": {**LAYOUT["sidebar"], "width": None, "pinned": []}}
    assert c.put(URL, json=layout2, headers=csrf(c)).status_code == 200
    assert c.get(URL).json()["preferences"] == layout2

    assert c.delete(URL, headers=csrf(c)).status_code == 204
    assert c.get(URL).json()["updated_at"] is None
    assert c.delete(URL, headers=csrf(c)).status_code == 204  # idempotent


@pytest.mark.db
@pytest.mark.parametrize(
    "bad",
    [
        {"sidebar": {"order": ["crm", "crm"], "hidden": [], "pinned": []}},  # duplicates
        {"sidebar": {"order": ["Not A Slug!"], "hidden": [], "pinned": []}},  # bad key
        {"sidebar": {"order": [], "hidden": [], "pinned": [], "width": 50}},  # too narrow
        {"sidebar": {"order": [], "hidden": [], "pinned": [], "width": 4000}},  # too wide
        {"topnav": {"order": [f"m{i}" for i in range(41)], "hidden": []}},  # too many
        {"dashboard": {"order": [], "hidden": [], "extra": 1}},  # unknown field
        {"dashboard": {"order": [], "hidden": [], "sizes": {"kpis": "huge"}}},  # bad size
        {"dashboard": {"order": [], "hidden": [], "sizes": {"Bad Key": "full"}}},  # bad key
        {"pages": {"Not A Page": {"order": [], "hidden": [], "collapsed": []}}},  # bad page key
        {"pages": {"crm": {"order": ["a", "a"], "hidden": [], "collapsed": []}}},  # duplicates
        {"pages": {"crm": {"order": [], "hidden": [], "collapsed": [], "x": 1}}},  # unknown
        {"pages": {f"p{i}": {"order": [], "hidden": [], "collapsed": []} for i in range(61)}},
        {"version": 2},
        {"theme": "anything"},  # unknown top-level key
    ],
)
def test_rejects_invalid_layouts(auth_client: TestClient, bad: dict[str, object]) -> None:
    c = auth_client
    signed_in(c, "prefs-invalid@example.com")
    r = c.put(URL, json=bad, headers=csrf(c))
    assert r.status_code == 422, r.text
    assert c.get(URL).json()["updated_at"] is None  # nothing stored


@pytest.mark.db
def test_older_layout_without_new_sections_still_loads(auth_client: TestClient) -> None:
    """Layouts saved before page panels and widget sizes existed keep working."""
    c = auth_client
    signed_in(c, "prefs-legacy@example.com")
    legacy = {k: v for k, v in LAYOUT.items() if k != "pages"}
    legacy["dashboard"] = {"order": ["kpis"], "hidden": []}
    r = c.put(URL, json=legacy, headers=csrf(c))
    assert r.status_code == 200, r.text
    got = r.json()["preferences"]
    assert got["pages"] == {}
    assert got["dashboard"] == {"order": ["kpis"], "hidden": [], "sizes": {}}


@pytest.mark.db
def test_rejects_an_oversized_layout_without_storing_it(auth_client: TestClient) -> None:
    c = auth_client
    signed_in(c, "prefs-big@example.com")
    keys = [f"panel-{i:02d}-{'x' * 30}" for i in range(40)]
    page = {"order": keys, "hidden": keys, "collapsed": keys}
    big = {**LAYOUT, "pages": {f"page-{i}": page for i in range(10)}}
    r = c.put(URL, json=big, headers=csrf(c))
    assert r.status_code == 422, r.text
    assert "too large" in r.text
    assert c.get(URL).json()["updated_at"] is None


@pytest.mark.db
def test_requires_session_and_csrf(auth_client: TestClient) -> None:
    c = auth_client
    assert c.get(URL).status_code == 401
    assert c.put(URL, json=LAYOUT).status_code == 401
    signed_in(c, "prefs-csrf@example.com")
    no_token = c.put(URL, json=LAYOUT)
    assert no_token.status_code == 403
    cross_site = c.put(URL, json=LAYOUT, headers={**csrf(c), "Origin": "https://evil.example"})
    assert cross_site.status_code == 403
    assert c.delete(URL).status_code == 403
    assert c.get(URL).json()["updated_at"] is None


@pytest.mark.db
def test_preferences_are_per_user(auth_env: str) -> None:
    from app.main import create_app

    app = create_app()
    with (
        TestClient(app, client=("203.0.113.7", 50000)) as a,
        TestClient(app, client=("203.0.113.8", 50000)) as b,
    ):
        signed_in(a, "prefs-a@example.com")
        signed_in(b, "prefs-b@example.com")
        assert a.put(URL, json=LAYOUT, headers=csrf(a)).status_code == 200
        assert b.get(URL).json()["updated_at"] is None
        assert b.delete(URL, headers=csrf(b)).status_code == 204
        assert a.get(URL).json()["preferences"] == LAYOUT
