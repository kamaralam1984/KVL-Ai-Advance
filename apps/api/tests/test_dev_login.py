"""Development-only auto sign-in (DEV_AUTO_LOGIN)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

pytestmark = pytest.mark.db


def test_dev_login_disabled_by_default(auth_client: TestClient) -> None:
    res = auth_client.get("/api/v1/auth/dev-login", follow_redirects=False)
    assert res.status_code == 404
    assert "kvl_session" not in res.cookies


def test_dev_login_signs_in_with_workspace(
    auth_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("DEV_AUTO_LOGIN", "true")
    get_settings.cache_clear()

    res = auth_client.get(
        "/api/v1/auth/dev-login?next=/telephony/providers", follow_redirects=False
    )
    assert res.status_code == 303 and res.headers["location"] == "/telephony/providers"
    me = auth_client.get("/api/v1/auth/me").json()
    assert me["user"]["email"] == "dev@kvl.local"
    assert me["active_tenant"]["role"] == "owner"
    assert "telephony.providers.manage" in me["active_tenant"]["permissions"]
    assert "platform_owner" in me["roles"]
    assert me["active_tenant"]["name"] == "Local Developer Workspace"

    # Already signed in: just redirects. Open redirects are rejected.
    again = auth_client.get("/api/v1/auth/dev-login?next=//evil.com", follow_redirects=False)
    assert again.status_code == 303 and again.headers["location"] == "/control-center"

    # A fresh browser reuses the same user and workspace.
    auth_client.cookies.clear()
    auth_client.get("/api/v1/auth/dev-login", follow_redirects=False)
    assert (
        auth_client.get("/api/v1/auth/me").json()["active_tenant"]["id"]
        == (me["active_tenant"]["id"])
    )
    tenants = auth_client.get("/api/v1/tenants").json()
    assert len(tenants["tenants"]) == 1


def test_dev_login_refused_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import Settings

    with pytest.raises(ValidationError, match="DEV_AUTO_LOGIN"):
        Settings(
            app_env="production",
            database_url="postgresql://u:p@db/x",
            dev_auto_login=True,
            session_cookie_secure=True,
            web_base_url="https://app.example.com",
            cors_origins=["https://app.example.com"],
            smtp_security="starttls",
            telephony_encryption_keys=["k"],
            public_api_base_url="https://api.example.com",
        )


def test_dev_login_uses_configured_existing_account(
    auth_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import get_settings
    from tests.auth_helpers import register

    register(auth_client, "owner@example.com")  # unverified, no workspace
    monkeypatch.setenv("DEV_AUTO_LOGIN", "true")
    monkeypatch.setenv("DEV_AUTO_LOGIN_EMAIL", "Owner@Example.com")
    get_settings.cache_clear()

    assert auth_client.get("/api/v1/auth/dev-login", follow_redirects=False).status_code == 303
    me = auth_client.get("/api/v1/auth/me").json()
    assert me["user"]["email"] == "owner@example.com" and me["user"]["email_verified"]
    assert me["active_tenant"]["role"] == "owner"
