"""Phase 20 — two-step sign-in: RFC 6238 vectors, enrollment, single-use codes (replay),
recovery codes, sign-in challenge (no session before the second factor, attempt-limited),
and MFA enforcement for platform tools."""

from __future__ import annotations

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.services import mfa
from tests.auth_helpers import csrf, login, signed_in
from tests.test_billing import grant


def test_rfc6238_reference_vector() -> None:
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # ASCII "12345678901234567890"
    assert mfa.totp(secret, mfa.current_step(59)) == "287082"  # RFC 6238 T=59, SHA1, last 6 digits
    assert mfa.totp(secret, mfa.current_step(1111111109)) == "081804"
    assert mfa.match_step(secret, "287082", after_step=None, now=59) == 1
    assert mfa.match_step(secret, "287082", after_step=1, now=59) is None  # used once, never again
    assert mfa.match_step(secret, "12345", after_step=None, now=59) is None


@pytest.fixture
def mfa_env(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("MFA_ENCRYPTION_KEYS", Fernet.generate_key().decode())
    monkeypatch.setenv("PLATFORM_MFA_REQUIRED", "true")
    get_settings.cache_clear()


@pytest.mark.db
def test_enroll_sign_in_recovery_and_platform_enforcement(
    auth_client: TestClient, db_session: Session, mfa_env: None
) -> None:
    c = auth_client
    signed_in(c, "mfa-owner@example.com")
    st = c.get("/api/v1/auth/mfa").json()
    assert (
        st["enabled"] is False and st["available"] is True and st["required_for_platform"] is True
    )

    # Platform tools need an MFA-verified session.
    grant(db_session, "mfa-owner@example.com", "platform_admin")
    blocked = c.get("/api/v1/platform/ops/health")
    assert (
        blocked.status_code == 403
        and blocked.json()["error"]["code"] == "mfa_required_for_platform"
    )

    started = c.post("/api/v1/auth/mfa/enroll", headers=csrf(c)).json()
    assert (
        started["otpauth_uri"].startswith("otpauth://totp/KVL%20AI%20CALL")
        and "secret=" in started["otpauth_uri"]
    )
    bad = c.post("/api/v1/auth/mfa/enroll/confirm", json={"code": "000000"}, headers=csrf(c))
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "mfa_invalid_code"
    code = mfa.totp(started["secret"], mfa.current_step())
    done = c.post("/api/v1/auth/mfa/enroll/confirm", json={"code": code}, headers=csrf(c)).json()
    codes = done["recovery_codes"]
    assert len(codes) == 10 and done["status"]["enabled"] and done["status"]["session_verified"]
    assert (
        c.get("/api/v1/platform/ops/health").status_code == 200
    )  # enrolling verified this session

    replay = c.post("/api/v1/auth/mfa/step-up", json={"code": code}, headers=csrf(c))
    assert replay.status_code == 400  # the same code never works twice

    # Sign-in: password alone gives no session.
    c.post("/api/v1/auth/logout", headers=csrf(c))
    r = login(c, "mfa-owner@example.com")
    assert r.status_code == 401 and r.json()["error"]["code"] == "mfa_required"
    challenge = r.json()["error"]["details"]["challenge"]
    assert c.get("/api/v1/auth/me").status_code == 401
    wrong = c.post("/api/v1/auth/mfa/verify", json={"challenge": challenge, "code": "999999"})
    assert wrong.status_code == 400
    ok = c.post("/api/v1/auth/mfa/verify", json={"challenge": challenge, "code": codes[0]})
    assert ok.status_code == 200 and ok.json()["user"]["email"] == "mfa-owner@example.com"
    assert c.get("/api/v1/auth/mfa").json()["recovery_codes_left"] == 9
    assert c.get("/api/v1/platform/ops/health").status_code == 200
    again = c.post("/api/v1/auth/mfa/verify", json={"challenge": challenge, "code": codes[1]})
    assert again.status_code == 401  # a challenge is single-use

    # Attempt limit: five wrong codes burn the challenge.
    c.post("/api/v1/auth/logout", headers=csrf(c))
    ch2 = login(c, "mfa-owner@example.com").json()["error"]["details"]["challenge"]
    for _ in range(4):
        assert (
            c.post("/api/v1/auth/mfa/verify", json={"challenge": ch2, "code": "111111"}).status_code
            == 400
        )
    assert (
        c.post("/api/v1/auth/mfa/verify", json={"challenge": ch2, "code": "111111"}).status_code
        == 401
    )
    assert (
        c.post("/api/v1/auth/mfa/verify", json={"challenge": ch2, "code": codes[1]}).status_code
        == 401
    )
    ch3 = login(c, "mfa-owner@example.com").json()["error"]["details"]["challenge"]
    assert (
        c.post("/api/v1/auth/mfa/verify", json={"challenge": ch3, "code": codes[0]}).status_code
        == 400
    )  # recovery code used up
    assert (
        c.post("/api/v1/auth/mfa/verify", json={"challenge": ch3, "code": codes[1]}).status_code
        == 200
    )

    # Turning MFA off needs a code and removes platform access from verified sessions.
    assert (
        c.post("/api/v1/auth/mfa/disable", json={"code": codes[2]}, headers=csrf(c)).json()[
            "enabled"
        ]
        is False
    )
    assert c.get("/api/v1/platform/ops/health").status_code == 403
    c.post("/api/v1/auth/logout", headers=csrf(c))
    assert login(c, "mfa-owner@example.com").status_code == 200  # back to password-only
    kinds = {e["event_type"] for e in c.get("/api/v1/auth/activity").json()["events"]}
    assert {"mfa_changed", "mfa_verify"} <= kinds


def test_mfa_unavailable_without_key(
    auth_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("MFA_ENCRYPTION_KEYS", "")
    get_settings.cache_clear()
    signed_in(auth_client, "mfa-nokey@example.com")
    r = auth_client.post("/api/v1/auth/mfa/enroll", headers=csrf(auth_client))
    assert r.status_code == 503 and r.json()["error"]["code"] == "mfa_unavailable"


def test_blank_platform_mfa_setting_means_default(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("PLATFORM_MFA_REQUIRED", "")  # what docker compose passes when unset
    get_settings.cache_clear()
    s = get_settings()
    assert s.platform_mfa_required is None and s.mfa_required_for_platform is False  # dev default
