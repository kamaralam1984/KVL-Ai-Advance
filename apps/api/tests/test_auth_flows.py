"""Registration, verification, login/logout, sessions, recovery (spec §13.1-13.4)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.security import hash_token
from app.db.models import AuthToken, Role, SecurityEvent, User, UserRole, UserSession
from tests.auth_helpers import (
    NEW_PASSWORD,
    STRONG_PASSWORD,
    csrf,
    emails_to,
    last_email,
    login,
    register,
    register_verified,
    replace_session_cookie,
    signed_in,
    token_from,
)

pytestmark = pytest.mark.db

ME = "/api/v1/auth/me"


def _events(db: Session, event_type: str) -> list[SecurityEvent]:
    db.expire_all()
    return list(db.scalars(select(SecurityEvent).where(SecurityEvent.event_type == event_type)))


# ---------------------------------------------------------------- registration


def test_register_creates_unverified_user_without_roles_and_sends_fragment_link(
    auth_client: TestClient, db_session: Session
) -> None:
    res = register(auth_client, "Asha@Example.com", name="  Asha   Rao ")
    assert res.status_code == 202
    assert res.json()["status"] == "accepted"

    user = db_session.scalar(select(User).where(User.email == "asha@example.com"))
    assert user is not None and user.email_verified_at is None
    assert user.full_name == "Asha Rao"
    assert user.password_hash.startswith("$argon2id$")
    assert STRONG_PASSWORD not in user.password_hash
    roles = db_session.scalars(
        select(Role.name)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(UserRole.user_id == user.id)
    ).all()
    assert roles == []  # no platform role; workspace roles come from workspaces (Phase 3)

    msg = last_email("asha@example.com", "email_verification")
    token = token_from(msg)
    assert "http://localhost:3000/verify-email#token=" in msg.text
    stored = db_session.scalar(select(AuthToken).where(AuthToken.user_id == user.id))
    assert stored is not None and stored.token_hash == hash_token(token) != token
    assert [e.outcome for e in _events(db_session, "registration")] == ["success"]


@pytest.mark.parametrize(
    ("payload", "status"),
    [
        ({"full_name": "A", "email": "not-an-email", "password": STRONG_PASSWORD}, 422),
        ({"full_name": "", "email": "a@example.com", "password": STRONG_PASSWORD}, 422),
        (
            {
                "full_name": "A",
                "email": "a@example.com",
                "password": STRONG_PASSWORD,
                "role": "owner",
            },
            422,
        ),
    ],
)
def test_register_rejects_invalid_input(
    auth_client: TestClient, payload: dict[str, str], status: int
) -> None:
    res = auth_client.post("/api/v1/auth/register", json=payload)
    assert res.status_code == status
    assert res.json()["error"]["code"] == "validation_error"


@pytest.mark.parametrize(
    ("password", "fragment"),
    [
        ("short-pass", "at least 12"),
        ("password1234", "too common"),
        ("aaaaaaaaaaaaaaa", "too common"),
        ("priyanka-secure-2026", "name or email"),
    ],
)
def test_register_enforces_password_policy(
    auth_client: TestClient, password: str, fragment: str
) -> None:
    res = register(auth_client, "priyanka@example.com", password, name="Priyanka Shah")
    assert res.status_code == 422
    err = res.json()["error"]
    assert err["code"] == "weak_password"
    assert any(fragment in p for p in err["details"]["problems"])


def test_duplicate_registration_is_indistinguishable(
    auth_client: TestClient, db_session: Session
) -> None:
    register_verified(auth_client, "dup@example.com")
    first = register(auth_client, "fresh@example.com").json()
    second = register(auth_client, "DUP@example.com", "another-long-passphrase").json()
    assert first == second  # same status + message for new and existing emails
    assert db_session.scalar(select(User).where(User.email == "dup@example.com")) is not None
    assert len(db_session.scalars(select(User)).all()) == 2
    assert last_email("dup@example.com").template == "account_exists"


def test_duplicate_unverified_registration_resends_verification(auth_client: TestClient) -> None:
    register(auth_client, "pending@example.com")
    first_token = token_from(last_email("pending@example.com"))
    register(auth_client, "pending@example.com")
    second_token = token_from(last_email("pending@example.com", "email_verification"))
    assert first_token != second_token
    # Superseded token can no longer be redeemed.
    assert (
        auth_client.post("/api/v1/auth/verify-email", json={"token": first_token}).status_code
        == 400
    )
    assert (
        auth_client.post("/api/v1/auth/verify-email", json={"token": second_token}).status_code
        == 200
    )


def test_registration_can_be_disabled(
    auth_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("REGISTRATION_ENABLED", "false")
    get_settings.cache_clear()
    res = register(auth_client, "closed@example.com")
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "registration_disabled"


def test_registration_rate_limited_per_ip(auth_client: TestClient) -> None:
    for i in range(10):
        assert register(auth_client, f"user{i}@example.com").status_code == 202
    res = register(auth_client, "user-over@example.com")
    assert res.status_code == 429
    assert res.json()["error"]["code"] == "rate_limited"
    assert int(res.headers["retry-after"]) > 0


# ---------------------------------------------------------------- verification


def test_verification_token_single_use_and_expiry(
    auth_client: TestClient, db_session: Session
) -> None:
    register(auth_client, "v@example.com")
    token = token_from(last_email("v@example.com"))
    assert auth_client.post("/api/v1/auth/verify-email", json={"token": token}).status_code == 200
    reused = auth_client.post("/api/v1/auth/verify-email", json={"token": token})
    assert reused.status_code == 400
    assert reused.json()["error"]["code"] == "token_invalid"

    register(auth_client, "exp@example.com")
    expired = token_from(last_email("exp@example.com"))
    db_session.execute(
        update(AuthToken)
        .where(AuthToken.token_hash == hash_token(expired))
        .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
    )
    db_session.commit()
    res = auth_client.post("/api/v1/auth/verify-email", json={"token": expired})
    assert res.status_code == 400 and res.json()["error"]["code"] == "token_expired"

    bogus = auth_client.post("/api/v1/auth/verify-email", json={"token": "x" * 43})
    assert bogus.status_code == 400 and bogus.json()["error"]["code"] == "token_invalid"
    assert {e.outcome for e in _events(db_session, "email_verification")} == {"success", "failure"}


def test_resend_verification_is_generic_and_rate_limited(auth_client: TestClient) -> None:
    unknown = auth_client.post(
        "/api/v1/auth/resend-verification", json={"email": "ghost@example.com"}
    )
    register(auth_client, "slow@example.com")
    known = auth_client.post("/api/v1/auth/resend-verification", json={"email": "slow@example.com"})
    assert unknown.status_code == known.status_code == 202
    assert unknown.json() == known.json()
    assert emails_to("ghost@example.com") == []
    assert len(emails_to("slow@example.com", "email_verification")) == 2
    for _ in range(2):
        auth_client.post("/api/v1/auth/resend-verification", json={"email": "slow@example.com"})
    limited = auth_client.post(
        "/api/v1/auth/resend-verification", json={"email": "slow@example.com"}
    )
    assert limited.status_code == 429


# ---------------------------------------------------------------- login


def test_unverified_user_cannot_sign_in(auth_client: TestClient) -> None:
    register(auth_client, "unv@example.com")
    res = login(auth_client, "unv@example.com")
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "email_not_verified"
    assert "kvl_session" not in auth_client.cookies


def test_login_sets_hardened_cookies_and_me_works(
    auth_client: TestClient, db_session: Session
) -> None:
    register_verified(auth_client, "me@example.com")
    res = login(auth_client, "ME@example.com")
    assert res.status_code == 200
    body = res.json()
    assert body["user"]["email"] == "me@example.com"
    assert body["roles"] == [] and body["permissions"] == []
    assert body["active_tenant"] is None
    assert body["mfa"] == {"available": False, "enabled": False}
    assert "password" not in res.text

    set_cookies = res.headers.get_list("set-cookie")
    session_cookie = next(c for c in set_cookies if c.startswith("kvl_session="))
    csrf_cookie = next(c for c in set_cookies if c.startswith("kvl_csrf="))
    assert "HttpOnly" in session_cookie and "samesite=lax" in session_cookie.lower()
    assert "Path=/" in session_cookie
    assert "HttpOnly" not in csrf_cookie
    raw = auth_client.cookies["kvl_session"]
    stored = db_session.scalars(select(UserSession)).one()
    assert stored.token_hash == hash_token(raw) != raw

    me = auth_client.get(ME)
    assert me.status_code == 200 and me.json()["session"]["id"] == str(stored.id)
    assert me.headers["cache-control"] == "no-store"


def test_login_failures_are_generic(auth_client: TestClient, db_session: Session) -> None:
    register_verified(auth_client, "real@example.com")
    wrong = login(auth_client, "real@example.com", "wrong-password-entirely")
    unknown = login(auth_client, "nobody@example.com", "wrong-password-entirely")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["error"]["message"] == unknown.json()["error"]["message"]
    assert wrong.json()["error"]["code"] == unknown.json()["error"]["code"] == "invalid_credentials"
    reasons = sorted(e.details["reason"] for e in _events(db_session, "login"))
    assert reasons == ["bad_password", "unknown_account"]
    assert all("nobody@example.com" not in str(e.details) for e in _events(db_session, "login"))


def test_login_throttles_account_after_repeated_failures(auth_client: TestClient) -> None:
    register_verified(auth_client, "target@example.com")
    for _ in range(10):
        assert login(auth_client, "target@example.com", "not-the-password!").status_code == 401
    # Even the correct password is throttled until the window passes (temporary, not a lockout).
    res = login(auth_client, "target@example.com")
    assert res.status_code == 429
    assert "retry-after" in res.headers


def test_login_throttles_per_ip(auth_client: TestClient) -> None:
    for i in range(30):
        login(auth_client, f"spray{i}@example.com", "not-the-password!")
    assert login(auth_client, "spray-final@example.com", "not-the-password!").status_code == 429


def test_disabled_account_cannot_sign_in(auth_client: TestClient, db_session: Session) -> None:
    register_verified(auth_client, "off@example.com")
    db_session.execute(
        update(User).where(User.email == "off@example.com").values(status="disabled")
    )
    db_session.commit()
    res = login(auth_client, "off@example.com")
    assert res.status_code == 403 and res.json()["error"]["code"] == "account_disabled"


def test_login_rotates_session_to_prevent_fixation(auth_client: TestClient) -> None:
    signed_in(auth_client, "fix@example.com")
    old = auth_client.cookies["kvl_session"]
    assert login(auth_client, "fix@example.com").status_code == 200
    new = auth_client.cookies["kvl_session"]
    assert new != old
    replace_session_cookie(auth_client, old)
    res = auth_client.get(ME)
    assert res.status_code == 401 and res.json()["error"]["code"] == "session_expired"


def test_new_device_sign_in_alert(auth_client: TestClient) -> None:
    register_verified(auth_client, "dev@example.com")
    login(
        auth_client,
        "dev@example.com",
        **{"User-Agent": "Mozilla/5.0 (Windows NT 10.0) Chrome/140.0"},
    )
    login(
        auth_client,
        "dev@example.com",
        **{"User-Agent": "Mozilla/5.0 (Windows NT 10.0) Chrome/140.0"},
    )
    assert emails_to("dev@example.com", "new_sign_in") == []
    login(auth_client, "dev@example.com", **{"User-Agent": "Mozilla/5.0 (iPhone) Safari/605.1"})
    alert = last_email("dev@example.com", "new_sign_in")
    assert "Safari on iOS" in alert.text


# ---------------------------------------------------------------- logout & sessions


def test_me_requires_authentication(auth_client: TestClient) -> None:
    res = auth_client.get(ME)
    assert res.status_code == 401 and res.json()["error"]["code"] == "not_authenticated"


def test_logout_requires_csrf_and_revokes_session(
    auth_client: TestClient, db_session: Session
) -> None:
    signed_in(auth_client, "out@example.com")
    token = auth_client.cookies["kvl_session"]
    denied = auth_client.post("/api/v1/auth/logout")
    assert denied.status_code == 403 and denied.json()["error"]["code"] == "csrf_failed"
    bad = auth_client.post(
        "/api/v1/auth/logout", headers={"X-CSRF-Token": "forged-value-1234567890"}
    )
    assert bad.status_code == 403

    res = auth_client.post("/api/v1/auth/logout", headers=csrf(auth_client))
    assert res.status_code == 204
    assert any(
        c.startswith('kvl_session=""') or "Max-Age=0" in c
        for c in res.headers.get_list("set-cookie")
    )
    session = db_session.scalars(select(UserSession)).one()
    assert session.revoked_at is not None and session.revoke_reason == "logout"

    replace_session_cookie(auth_client, token)
    assert auth_client.get(ME).status_code == 401
    # Logging out again (no valid session) is harmless.
    auth_client.cookies.clear()
    assert auth_client.post("/api/v1/auth/logout").status_code == 204


@pytest.mark.parametrize("field", ["last_seen_at", "expires_at"])
def test_idle_and_absolute_session_expiry(
    auth_client: TestClient, db_session: Session, field: str
) -> None:
    signed_in(auth_client, f"{field}@example.com")
    long_ago = datetime.now(UTC) - timedelta(days=30)
    db_session.execute(update(UserSession).values({field: long_ago}))
    db_session.commit()
    res = auth_client.get(ME)
    assert res.status_code == 401 and res.json()["error"]["code"] == "session_expired"


def test_session_listing_and_revocation(auth_env: str) -> None:
    from app.main import create_app

    app = create_app()
    with (
        TestClient(app, client=("203.0.113.10", 1)) as laptop,
        TestClient(app, client=("198.51.100.7", 1)) as phone,
        TestClient(app, client=("198.51.100.8", 1)) as tablet,
        TestClient(app, client=("198.51.100.9", 1)) as stranger,
    ):
        signed_in(laptop, "multi@example.com")
        login(phone, "multi@example.com")
        login(tablet, "multi@example.com")
        sessions = laptop.get("/api/v1/auth/sessions").json()["sessions"]
        assert len(sessions) == 3
        assert sum(s["current"] for s in sessions) == 1
        phone_id = next(s["id"] for s in sessions if s["ip_address"] == "198.51.100.7")

        # Another user cannot revoke (or detect) this user's sessions.
        signed_in(stranger, "stranger@example.com")
        probe = stranger.delete(f"/api/v1/auth/sessions/{phone_id}", headers=csrf(stranger))
        assert probe.status_code == 404

        assert (
            laptop.delete(f"/api/v1/auth/sessions/{phone_id}", headers=csrf(laptop)).status_code
            == 204
        )
        assert phone.get(ME).status_code == 401
        assert tablet.get(ME).status_code == 200

        res = laptop.post("/api/v1/auth/sessions/revoke-all", headers=csrf(laptop))
        assert res.json() == {"revoked": 1}
        assert tablet.get(ME).status_code == 401
        assert laptop.get(ME).status_code == 200


# ---------------------------------------------------------------- password recovery


def test_password_reset_full_flow(auth_env: str, db_session: Session) -> None:
    from app.main import create_app

    app = create_app()
    with (
        TestClient(app, client=("203.0.113.10", 1)) as browser,
        TestClient(app, client=("203.0.113.11", 1)) as other,
    ):
        signed_in(browser, "reset@example.com")
        login(other, "reset@example.com")

        unknown = browser.post(
            "/api/v1/auth/password-reset/request", json={"email": "none@example.com"}
        )
        known = browser.post(
            "/api/v1/auth/password-reset/request", json={"email": "reset@example.com"}
        )
        assert unknown.status_code == known.status_code == 202
        assert unknown.json() == known.json()
        assert emails_to("none@example.com") == []

        msg = last_email("reset@example.com", "password_reset")
        assert "/reset-password#token=" in msg.text
        token = token_from(msg)

        weak = browser.post(
            "/api/v1/auth/password-reset/complete", json={"token": token, "new_password": "short"}
        )
        assert weak.status_code == 422  # token stays usable after a weak attempt

        done = browser.post(
            "/api/v1/auth/password-reset/complete",
            json={"token": token, "new_password": NEW_PASSWORD},
        )
        assert done.status_code == 200
        assert browser.get(ME).status_code == 401 and other.get(ME).status_code == 401
        assert last_email("reset@example.com").template == "password_changed"

        reused = browser.post(
            "/api/v1/auth/password-reset/complete",
            json={"token": token, "new_password": NEW_PASSWORD},
        )
        assert reused.status_code == 400 and reused.json()["error"]["code"] == "token_invalid"
        assert login(browser, "reset@example.com").status_code == 401
        assert login(browser, "reset@example.com", NEW_PASSWORD).status_code == 200
    completes = _events(db_session, "password_reset_complete")
    assert any(e.outcome == "success" and e.details["sessions_revoked"] == 2 for e in completes)


def test_password_reset_token_expiry_and_supersession(
    auth_client: TestClient, db_session: Session
) -> None:
    register_verified(auth_client, "exp-reset@example.com")
    auth_client.post("/api/v1/auth/password-reset/request", json={"email": "exp-reset@example.com"})
    first = token_from(last_email("exp-reset@example.com", "password_reset"))
    auth_client.post("/api/v1/auth/password-reset/request", json={"email": "exp-reset@example.com"})
    second = token_from(last_email("exp-reset@example.com", "password_reset"))
    superseded = auth_client.post(
        "/api/v1/auth/password-reset/complete", json={"token": first, "new_password": NEW_PASSWORD}
    )
    assert superseded.status_code == 400

    db_session.execute(
        update(AuthToken)
        .where(AuthToken.token_hash == hash_token(second))
        .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
    )
    db_session.commit()
    expired = auth_client.post(
        "/api/v1/auth/password-reset/complete", json={"token": second, "new_password": NEW_PASSWORD}
    )
    assert expired.status_code == 400 and expired.json()["error"]["code"] == "token_expired"

    for _ in range(1):
        auth_client.post(
            "/api/v1/auth/password-reset/request", json={"email": "exp-reset@example.com"}
        )
    limited = auth_client.post(
        "/api/v1/auth/password-reset/request", json={"email": "exp-reset@example.com"}
    )
    assert limited.status_code == 429


def test_password_reset_verifies_unverified_email(auth_client: TestClient) -> None:
    register(auth_client, "late@example.com")
    auth_client.post("/api/v1/auth/password-reset/request", json={"email": "late@example.com"})
    token = token_from(last_email("late@example.com", "password_reset"))
    auth_client.post(
        "/api/v1/auth/password-reset/complete", json={"token": token, "new_password": NEW_PASSWORD}
    )
    assert login(auth_client, "late@example.com", NEW_PASSWORD).status_code == 200


def test_password_change_rotates_session_and_signs_out_others(auth_env: str) -> None:
    from app.main import create_app

    app = create_app()
    with (
        TestClient(app, client=("203.0.113.10", 1)) as me,
        TestClient(app, client=("203.0.113.12", 1)) as other,
    ):
        signed_in(me, "chg@example.com")
        login(other, "chg@example.com")
        before = me.cookies["kvl_session"]
        body = {"current_password": STRONG_PASSWORD, "new_password": NEW_PASSWORD}

        assert me.post("/api/v1/auth/password/change", json=body).status_code == 403  # no CSRF
        wrong = me.post(
            "/api/v1/auth/password/change",
            json={**body, "current_password": "definitely-not-it"},
            headers=csrf(me),
        )
        assert (
            wrong.status_code == 403 and wrong.json()["error"]["code"] == "invalid_current_password"
        )
        same = me.post(
            "/api/v1/auth/password/change",
            json={"current_password": STRONG_PASSWORD, "new_password": STRONG_PASSWORD},
            headers=csrf(me),
        )
        assert same.status_code == 422

        ok = me.post("/api/v1/auth/password/change", json=body, headers=csrf(me))
        assert ok.status_code == 200
        assert me.cookies["kvl_session"] != before
        assert me.get(ME).status_code == 200
        assert other.get(ME).status_code == 401
        replace_session_cookie(me, before)
        assert me.get(ME).status_code == 401
    assert last_email("chg@example.com").template == "password_changed"


def test_own_activity_lists_only_own_events(auth_client: TestClient) -> None:
    signed_in(auth_client, "act@example.com")
    events = auth_client.get("/api/v1/auth/activity").json()["events"]
    types = {e["event_type"] for e in events}
    assert {"registration", "email_verification", "login"} <= types
