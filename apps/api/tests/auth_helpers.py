"""Helpers shared by the Phase 2 auth test modules."""

from __future__ import annotations

import re
from typing import Any

from fastapi.testclient import TestClient

from app.services.email import MEMORY_OUTBOX, OutgoingEmail

STRONG_PASSWORD = "correct-horse-battery-staple"
NEW_PASSWORD = "violet-lantern-orbit-meadow"
_TOKEN_RE = re.compile(r"#token=([A-Za-z0-9_-]+)")


def last_email(to: str, template: str | None = None) -> OutgoingEmail:
    for msg in reversed(MEMORY_OUTBOX):
        if msg.to == to and (template is None or msg.template == template):
            return msg
    raise AssertionError(f"no email to {to} ({template})")


def emails_to(to: str, template: str | None = None) -> list[OutgoingEmail]:
    return [m for m in MEMORY_OUTBOX if m.to == to and (template is None or m.template == template)]


def token_from(msg: OutgoingEmail) -> str:
    match = _TOKEN_RE.search(msg.text)
    assert match, "email has no token link"
    return match.group(1)


def register(
    client: TestClient, email: str, password: str = STRONG_PASSWORD, name: str = "Test User"
) -> Any:
    return client.post(
        "/api/v1/auth/register", json={"full_name": name, "email": email, "password": password}
    )


def register_verified(
    client: TestClient, email: str, password: str = STRONG_PASSWORD, name: str = "Test User"
) -> None:
    assert register(client, email, password, name).status_code == 202
    token = token_from(last_email(email, "email_verification"))
    assert client.post("/api/v1/auth/verify-email", json={"token": token}).status_code == 200


def login(client: TestClient, email: str, password: str = STRONG_PASSWORD, **headers: str) -> Any:
    return client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}, headers=headers
    )


def csrf(client: TestClient) -> dict[str, str]:
    token = client.cookies.get("kvl_csrf")
    assert token, "no csrf cookie"
    return {"X-CSRF-Token": token}


def signed_in(client: TestClient, email: str, password: str = STRONG_PASSWORD) -> None:
    register_verified(client, email, password)
    assert login(client, email, password).status_code == 200


# ---------------------------------------------------------------------------- Phase 3


def create_workspace(client: TestClient, name: str, slug: str | None = None, **extra: Any) -> Any:
    body: dict[str, Any] = {"name": name, **extra}
    if slug is not None:
        body["slug"] = slug
    return client.post("/api/v1/tenants", json=body, headers=csrf(client))


def workspace_id(client: TestClient, name: str, slug: str | None = None) -> str:
    res = create_workspace(client, name, slug)
    assert res.status_code == 201, res.text
    return str(res.json()["id"])


def invite_and_accept(
    owner: TestClient, member: TestClient, tenant_id: str, email: str, role: str
) -> str:
    """Owner invites `email`; `member` (signed in as that email) accepts. Returns membership id."""
    res = owner.post(
        f"/api/v1/tenants/{tenant_id}/invitations",
        json={"email": email, "role": role},
        headers=csrf(owner),
    )
    assert res.status_code == 201, res.text
    token = token_from(last_email(email, "tenant_invitation"))
    accepted = member.post(
        "/api/v1/invitations/accept", json={"token": token}, headers=csrf(member)
    )
    assert accepted.status_code == 200, accepted.text
    members = owner.get(f"/api/v1/tenants/{tenant_id}/members").json()["members"]
    return str(next(m["id"] for m in members if m["email"] == email))


def replace_session_cookie(client: TestClient, value: str) -> None:
    """Make the client send exactly this session cookie.

    Starlette's TestClient uses httpx2 when it is installed (it arrives with the
    anthropic SDK). Its cookie jar keeps a domain-less `set()` as a *second* cookie
    next to the server-set one, so the request would carry both. Replace it in place.
    """
    jar = client.cookies.jar
    for cookie in list(jar):
        if cookie.name == "kvl_session":
            jar.clear(cookie.domain, cookie.path, cookie.name)
    client.cookies.set("kvl_session", value, domain="testserver.local", path="/")
