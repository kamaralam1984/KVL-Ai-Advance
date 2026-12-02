"""Security controls: origin/CSRF, headers, CORS, client IP, password policy,
configuration guards and sensitive-data logging (spec §13.6)."""

from __future__ import annotations

import json
import logging

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.client_info import resolve_client_ip
from app.core.config import Settings
from app.core.logging import JsonFormatter
from app.core.security import password_problems
from app.services.user_agent import describe_user_agent

# ------------------------------------------------------------------ unit level


def test_trusted_proxy_resolution() -> None:
    # Untrusted peer: X-Forwarded-For is ignored (prevents IP spoofing).
    assert resolve_client_ip("198.51.100.1", "1.2.3.4", []) == "198.51.100.1"
    assert resolve_client_ip("198.51.100.1", "1.2.3.4", ["10.0.0.0/8"]) == "198.51.100.1"
    # Trusted proxy: right-most untrusted hop is the client.
    assert resolve_client_ip("10.0.0.5", "1.2.3.4, 10.0.0.9", ["10.0.0.0/8"]) == "1.2.3.4"
    assert resolve_client_ip("10.0.0.5", "spoofed, 1.2.3.4", ["10.0.0.0/8"]) == "1.2.3.4"
    assert resolve_client_ip("10.0.0.5", "garbage", ["10.0.0.0/8"]) == "10.0.0.5"
    assert resolve_client_ip("127.0.0.1", "203.0.113.9", ["localhost"]) == "203.0.113.9"
    assert resolve_client_ip("testclient", None, []) is None


def test_password_policy_is_length_based() -> None:
    assert password_problems("tangerine river quietly", min_length=12) == []
    assert password_problems("a" * 129, min_length=12)
    assert password_problems("abcdefghijklm", min_length=12)  # sequence
    assert password_problems("rahul-strong-2026", min_length=12, email="rahul@x.com")
    # No composition rules: lowercase-only passphrases are fine.
    assert password_problems("purple monkey dishwasher", min_length=12) == []


def test_user_agent_labels() -> None:
    assert describe_user_agent(None) == "Unknown device"
    assert (
        describe_user_agent("Mozilla/5.0 (Macintosh; Mac OS X 14) Version/18 Safari/605")
        == "Safari on macOS"
    )
    assert describe_user_agent("Mozilla/5.0 (X11; Linux) Chrome/140 Edg/140") == "Edge on Linux"


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"session_cookie_secure": False}, "SESSION_COOKIE_SECURE"),
        ({"web_base_url": "http://app.example.com"}, "WEB_BASE_URL"),
        ({"rate_limit_enabled": False}, "Rate limiting"),
        ({"email_backend": "memory"}, "EMAIL_BACKEND"),
        ({"smtp_security": "none"}, "SMTP_SECURITY"),
    ],
)
def test_production_requires_secure_auth_configuration(
    overrides: dict[str, object], message: str
) -> None:
    base: dict[str, object] = {
        "app_env": "production",
        "database_url": "postgresql://u:p@db/x",
        "cors_origins": ["https://app.example.com"],
        "session_cookie_secure": True,
        "web_base_url": "https://app.example.com",
        "email_backend": "smtp",
        "smtp_security": "starttls",
        "telephony_encryption_keys": "dGVzdC1rZXktdGVzdC1rZXktdGVzdC1rZXktdGVzdDA=",
        "mfa_encryption_keys": "dGVzdC1rZXktdGVzdC1rZXktdGVzdC1rZXktdGVzdDA=",
        "public_api_base_url": "https://api.example.com",
    }
    Settings(**base)  # type: ignore[arg-type]  # valid baseline
    with pytest.raises(ValidationError, match=message):
        Settings(**{**base, **overrides})  # type: ignore[arg-type]


def test_secure_cookies_use_host_prefix() -> None:
    from app.core.auth import cookie_names

    secure = Settings(database_url="postgresql://u:p@db/x", session_cookie_secure=True)  # type: ignore[arg-type]
    assert cookie_names(secure).session == "__Host-kvl_session"
    assert cookie_names(secure).csrf == "__Host-kvl_csrf"


# ------------------------------------------------------------------ HTTP level (no DB)


def test_api_security_headers(client: TestClient) -> None:
    res = client.get("/api/v1/health")
    h = res.headers
    assert h["x-content-type-options"] == "nosniff"
    assert h["x-frame-options"] == "DENY"
    assert h["referrer-policy"] == "no-referrer"
    assert h["cache-control"] == "no-store"
    assert "default-src 'none'" in h["content-security-policy"]
    assert "strict-transport-security" not in h  # HSTS only in staging/production


def test_cors_allows_csrf_header_for_trusted_origin_only(client: TestClient) -> None:
    pre = client.options(
        "/api/v1/auth/login",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,x-csrf-token",
        },
    )
    assert pre.status_code == 200
    assert pre.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert pre.headers["access-control-allow-credentials"] == "true"
    evil = client.options(
        "/api/v1/auth/login",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in evil.headers


@pytest.mark.parametrize(
    "headers",
    [{"Origin": "https://evil.example"}, {"Sec-Fetch-Site": "cross-site"}],
)
def test_cross_site_state_change_blocked_before_any_work(
    client: TestClient, headers: dict[str, str]
) -> None:
    # Rejected by the origin guard before the (unreachable) database is touched.
    res = client.post(
        "/api/v1/auth/login", json={"email": "a@example.com", "password": "x"}, headers=headers
    )
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "origin_not_allowed"


# ------------------------------------------------------------------ sensitive logging (DB)


@pytest.mark.db
def test_logs_never_contain_passwords_tokens_or_links(
    auth_client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    from tests.auth_helpers import (
        NEW_PASSWORD,
        STRONG_PASSWORD,
        last_email,
        login,
        register,
        token_from,
    )

    caplog.set_level(logging.DEBUG)
    register(auth_client, "logs@example.com")
    verify_token = token_from(last_email("logs@example.com"))
    auth_client.post("/api/v1/auth/verify-email", json={"token": verify_token})
    login(auth_client, "logs@example.com")
    login(auth_client, "logs@example.com", "wrong-password-value")
    session_token = auth_client.cookies["kvl_session"]
    auth_client.post("/api/v1/auth/password-reset/request", json={"email": "logs@example.com"})
    reset_token = token_from(last_email("logs@example.com", "password_reset"))
    auth_client.post(
        "/api/v1/auth/password-reset/complete",
        json={"token": reset_token, "new_password": NEW_PASSWORD},
    )

    formatter = JsonFormatter("test")
    output = "\n".join(formatter.format(r) for r in caplog.records)
    assert output, "expected log output"
    for secret in (
        STRONG_PASSWORD,
        NEW_PASSWORD,
        "wrong-password-value",
        verify_token,
        reset_token,
        session_token,
    ):
        assert secret not in output
    assert "reset-password#" not in output and "verify-email#" not in output
    assert "logs@example.com" not in output  # emails are not logged
    events = [json.loads(line) for line in output.splitlines() if '"security_event"' in line]
    assert {e["event_type"] for e in events} >= {"registration", "login", "password_reset_complete"}


def test_production_requires_mfa_key_and_platform_mfa() -> None:
    base: dict[str, object] = {
        "app_env": "production",
        "database_url": "postgresql://u:p@db/x",
        "cors_origins": ["https://app.example.com"],
        "session_cookie_secure": True,
        "web_base_url": "https://app.example.com",
        "smtp_security": "starttls",
        "telephony_encryption_keys": "dGVzdC1rZXktdGVzdC1rZXktdGVzdC1rZXktdGVzdDA=",
        "public_api_base_url": "https://api.example.com",
    }
    with pytest.raises(ValidationError, match="MFA_ENCRYPTION_KEYS"):
        Settings(**base)  # type: ignore[arg-type]
    ok = Settings(**{**base, "mfa_encryption_keys": "dGVzdC1rZXktdGVzdC1rZXktdGVzdC1rZXktdGVzdDA="})  # type: ignore[arg-type]
    assert ok.mfa_required_for_platform is True  # on by default in production
    with pytest.raises(ValidationError, match="PLATFORM_MFA_REQUIRED"):
        Settings(
            **{
                **base,
                "mfa_encryption_keys": "dGVzdC1rZXktdGVzdC1rZXktdGVzdC1rZXktdGVzdDA=",
                "platform_mfa_required": False,
            }
        )  # type: ignore[arg-type]
