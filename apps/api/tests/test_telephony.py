"""Telephony (spec §23): adapter contract, secrets, provider lifecycle, numbers,
call policy + idempotency + reconciliation, webhooks (signature, replay, dedupe,
out-of-order), hangup, diagnostics, tenant isolation.

Twilio is emulated with httpx.MockTransport using Twilio's documented response
shapes; no real network or account is used."""

from __future__ import annotations

import base64
import hashlib
import hmac
import itertools
import json
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs, urlencode

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.telephony.adapters.base import CallRequest, ProviderError
from app.services.telephony.adapters.twilio import TwilioAdapter
from app.services.telephony.lifecycle import can_transition
from tests.auth_helpers import csrf, invite_and_accept, signed_in, workspace_id

SID = "AC" + "a1" * 16
TOKEN = "f" * 32
BAD_TOKEN = "0" * 32
PUBLIC_BASE = "https://api.kvl.example"
FROM = "+14155550100"
NUMBERS_URI = f"/2010-04-01/Accounts/{SID}/IncomingPhoneNumbers.json"


@dataclass
class FakeTwilio:
    """Minimal Twilio REST emulation (2010-04-01)."""

    status: str = "active"
    numbers: list[dict[str, Any]] = field(
        default_factory=lambda: [
            {
                "sid": "PN" + "1" * 32,
                "phone_number": FROM,
                "friendly_name": "Main",
                "iso_country": "US",
                "capabilities": {"voice": True, "sms": True},
            },
            {
                "sid": "PN" + "2" * 32,
                "phone_number": "+14155550101",
                "friendly_name": "SMS only",
                "iso_country": "US",
                "capabilities": {"voice": False, "sms": True},
            },
        ]
    )
    calls: dict[str, dict[str, Any]] = field(default_factory=dict)
    create_mode: str = "ok"  # ok | timeout | invalid_to | rate | outage
    creates: int = 0
    last_create: dict[str, list[str]] = field(default_factory=dict)
    outage: bool = False  # every request → 503 (provider outage)
    requests: int = 0
    seq: Iterator[int] = field(default_factory=lambda: itertools.count(1))

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests += 1
        if self.outage:
            return httpx.Response(503, json={"code": 20503, "status": 503})
        auth = request.headers.get("authorization", "")
        expected = "Basic " + base64.b64encode(f"{SID}:{TOKEN}".encode()).decode()
        if auth != expected:
            return httpx.Response(
                401, json={"code": 20003, "message": "Authenticate", "status": 401}
            )
        path = request.url.path.split(f"/Accounts/{SID}", 1)[-1]
        if path == ".json":
            return httpx.Response(
                200,
                json={"sid": SID, "status": self.status, "type": "Full", "friendly_name": "Acme"},
            )
        if path == "/IncomingPhoneNumbers.json":
            page = request.url.params.get("Page", "0")
            if page == "0":
                return httpx.Response(
                    200,
                    json={
                        "incoming_phone_numbers": self.numbers[:1],
                        "next_page_uri": f"{NUMBERS_URI}?Page=1",
                    },
                )
            return httpx.Response(
                200, json={"incoming_phone_numbers": self.numbers[1:], "next_page_uri": None}
            )
        if path == "/Calls.json" and request.method == "POST":
            self.creates += 1
            form = parse_qs(request.content.decode())
            self.last_create = form  # what was sent (e.g. the TwiML), for assertions
            if self.create_mode == "timeout":
                sid = f"CA{next(self.seq):032d}"
                self.calls[sid] = self._call(
                    sid, form, "queued"
                )  # created at Twilio, but response lost
                raise httpx.ReadTimeout("timed out", request=request)
            if self.create_mode == "invalid_to":
                return httpx.Response(
                    400, json={"code": 21211, "message": "Invalid 'To' Phone Number", "status": 400}
                )
            if self.create_mode == "outage":
                return httpx.Response(503, json={"code": 20503, "status": 503})
            if self.create_mode == "rate":
                return httpx.Response(
                    429, headers={"Retry-After": "7"}, json={"code": 20429, "status": 429}
                )
            assert form["StatusCallbackEvent"] == ["initiated", "ringing", "answered", "completed"]
            sid = f"CA{next(self.seq):032d}"
            self.calls[sid] = self._call(sid, form, "queued")
            return httpx.Response(201, json=self.calls[sid])
        if path == "/Calls.json":
            to = request.url.params.get("To")
            return httpx.Response(
                200, json={"calls": [c for c in self.calls.values() if c["to"] == to]}
            )
        if path.startswith("/Calls/"):
            sid = path.split("/")[2].removesuffix(".json")
            if sid not in self.calls:
                return httpx.Response(404, json={"code": 20404, "status": 404})
            if request.method == "POST":
                self.calls[sid]["status"] = parse_qs(request.content.decode())["Status"][0]
            return httpx.Response(200, json=self.calls[sid])
        return httpx.Response(404, json={"code": 20404})

    @staticmethod
    def _call(sid: str, form: dict[str, list[str]], status: str) -> dict[str, Any]:
        return {
            "sid": sid,
            "status": status,
            "to": form["To"][0],
            "from": form["From"][0],
            "date_created": datetime.now(UTC).strftime("%a, %d %b %Y %H:%M:%S +0000"),
            "start_time": None,
            "end_time": None,
            "duration": None,
        }


def adapter(fake: FakeTwilio, token: str = TOKEN) -> TwilioAdapter:
    return TwilioAdapter(
        account_sid=SID,
        auth_token=token,
        base_url="https://api.twilio.com",
        timeout_s=2,
        transport=httpx.MockTransport(fake.handler),
    )


def sign(url: str, params: dict[str, str], token: str = TOKEN) -> str:
    payload = url + "".join(f"{k}{params[k]}" for k in sorted(params))
    return base64.b64encode(
        hmac.new(token.encode(), payload.encode(), hashlib.sha1).digest()
    ).decode()


# ------------------------------------------------------------------ adapter contract (no DB)


def test_adapter_contract_success_paths() -> None:
    fake = FakeTwilio()
    a = adapter(fake)
    acct = a.validate_credentials()
    assert acct.ok and acct.account_type == "Full"
    assert a.get_capabilities().outbound_calls
    nums = a.list_numbers()  # follows next_page_uri
    assert [n.number_e164 for n in nums] == [FROM, "+14155550101"] and nums[1].outbound is False
    info = a.initiate_call(CallRequest(FROM, "+14155550123", "https://x/cb", "Hi & <bye>"))
    assert info.normalized_status == "queued" and info.provider_call_id.startswith("CA")
    assert a.get_call_status(info.provider_call_id).provider_status == "queued"
    assert a.hangup_call(info.provider_call_id, "ringing").normalized_status == "cancelled"


@pytest.mark.parametrize(
    ("mode", "code", "ambiguous"),
    [
        ("timeout", "timeout", True),
        ("invalid_to", "invalid_destination", False),
        ("rate", "rate_limited", False),
        ("outage", "unavailable", True),
    ],
)
def test_adapter_error_normalisation(mode: str, code: str, ambiguous: bool) -> None:
    fake = FakeTwilio(create_mode=mode)
    with pytest.raises(ProviderError) as exc:
        adapter(fake).initiate_call(CallRequest(FROM, "+14155550123", "https://x/cb", "hi"))
    assert exc.value.code == code and exc.value.ambiguous is ambiguous
    assert fake.creates == 1  # writes are never retried automatically
    if mode == "rate":
        assert exc.value.retry_after_s == 7


def test_adapter_auth_and_account_state() -> None:
    with pytest.raises(ProviderError) as exc:
        adapter(FakeTwilio(), BAD_TOKEN).validate_credentials()
    assert exc.value.code == "auth_failed"
    with pytest.raises(ProviderError) as exc:
        adapter(FakeTwilio(status="suspended")).validate_credentials()
    assert exc.value.code == "account_suspended"


def test_webhook_signature_and_parsing() -> None:
    a = adapter(FakeTwilio())
    url = "https://api.kvl.example/api/v1/webhooks/telephony/twilio/abc"
    params = {
        "CallSid": "CA1",
        "CallStatus": "in-progress",
        "SequenceNumber": "2",
        "To": "+14155550123",
        "From": FROM,
    }
    assert a.verify_webhook(url, params, {"x-twilio-signature": sign(url, params)})
    assert not a.verify_webhook(
        url, {**params, "CallStatus": "completed"}, {"x-twilio-signature": sign(url, params)}
    )
    assert not a.verify_webhook(url + "x", params, {"x-twilio-signature": sign(url, params)})
    assert not a.verify_webhook(url, params, {})
    ev = TwilioAdapter.parse_webhook(params)
    assert (
        ev.normalized_status == "in_progress"
        and ev.event_type == "call.answered"
        and ev.provider_event_id == "CA1:2"
    )
    assert (
        ev.redacted["To"] != "+14155550123" and "•" in ev.redacted["To"]
    )  # numbers masked in stored payloads


def test_lifecycle_rules() -> None:
    assert can_transition("queued", "ringing") and can_transition("ringing", "completed")
    assert not can_transition("completed", "ringing")  # terminal never regresses
    assert not can_transition("in_progress", "ringing")  # no backwards steps
    assert not can_transition("ringing", "unknown")  # never downgrade to unknown
    assert can_transition("unknown", "completed")


# ------------------------------------------------------------------ API (DB)


@pytest.fixture
def tel(auth_env: str, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    from app.core.config import get_settings
    from app.main import create_app
    from app.services.telephony import circuit, registry

    monkeypatch.setenv("TELEPHONY_ENCRYPTION_KEYS", Fernet.generate_key().decode())
    monkeypatch.setenv("PUBLIC_API_BASE_URL", PUBLIC_BASE)
    get_settings.cache_clear()
    fake = FakeTwilio()
    registry._TEST_TRANSPORT["twilio"] = httpx.MockTransport(fake.handler)
    circuit.reset_all()
    app = create_app()
    owner = TestClient(app, client=("203.0.113.180", 1))
    manager = TestClient(app, client=("203.0.113.181", 1))
    hook = TestClient(app, client=("198.51.100.200", 1))
    for c in (owner, manager, hook):
        c.__enter__()
    try:
        signed_in(owner, "tel-owner@example.com")
        signed_in(manager, "tel-mgr@example.com")
        t = workspace_id(owner, "Tel Co", "tel-co")
        invite_and_accept(owner, manager, t, "tel-mgr@example.com", "manager")
        yield {"t": t, "owner": owner, "manager": manager, "hook": hook, "fake": fake}
    finally:
        registry._TEST_TRANSPORT["twilio"] = None
        for c in (owner, manager, hook):
            c.__exit__(None, None, None)


def u(t: str, path: str) -> str:
    return f"/api/v1/tenants/{t}/telephony{path}"


def connected_provider(o: TestClient, t: str) -> dict:  # type: ignore[type-arg]
    p = o.post(
        u(t, "/providers"),
        json={
            "provider_key": "twilio",
            "display_name": "Twilio Prod",
            "environment": "production",
            "config": {"account_sid": SID, "auth_token": TOKEN},
        },
        headers=csrf(o),
    ).json()
    assert (
        o.post(u(t, f"/providers/{p['id']}/test"), headers=csrf(o)).json()["status"] == "connected"
    )
    assert o.post(u(t, f"/providers/{p['id']}/activate"), headers=csrf(o)).json()["enabled"] is True
    o.post(u(t, f"/providers/{p['id']}/numbers/sync"), headers=csrf(o))
    return p


def from_number(o: TestClient, t: str) -> str:
    return next(n["id"] for n in o.get(u(t, "/numbers")).json() if n["number"] == FROM)


@pytest.mark.db
def test_provider_lifecycle_and_secret_safety(tel: dict, db_session: Session) -> None:  # type: ignore[type-arg]
    t, o = tel["t"], tel["owner"]
    bad = o.post(
        u(t, "/providers"),
        json={
            "provider_key": "twilio",
            "display_name": "x",
            "environment": "production",
            "config": {"account_sid": "nope", "auth_token": TOKEN},
        },
        headers=csrf(o),
    )
    assert bad.status_code == 400 and bad.json()["error"]["details"]["field"] == "account_sid"
    res = o.post(
        u(t, "/providers"),
        json={
            "provider_key": "twilio",
            "display_name": "Twilio",
            "environment": "sandbox",
            "config": {"account_sid": SID, "auth_token": BAD_TOKEN},
        },
        headers=csrf(o),
    )
    p = res.json()
    assert res.status_code == 201 and p["status"] == "configured" and p["enabled"] is False
    assert p["credential_hint"] == "••••0000" and p["webhook_url"].startswith(PUBLIC_BASE)
    assert BAD_TOKEN not in res.text
    cipher = db_session.execute(text("SELECT ciphertext FROM telephony_secrets")).scalar()
    assert BAD_TOKEN.encode() not in bytes(cipher)  # encrypted at rest

    assert (
        o.post(u(t, f"/providers/{p['id']}/activate"), headers=csrf(o)).json()["error"]["code"]
        == "test_required"
    )
    failed = o.post(u(t, f"/providers/{p['id']}/test"), headers=csrf(o)).json()
    assert (
        failed["status"] == "error" and failed["last_test_result"] == "auth_failed"
    )  # never "connected" on saved creds
    rotated = o.post(
        u(t, f"/providers/{p['id']}/rotate-credentials"),
        json={"config": {"account_sid": SID, "auth_token": TOKEN}},
        headers=csrf(o),
    ).json()
    assert rotated["status"] == "configured" and rotated["credential_hint"] == "••••ffff"
    assert (
        db_session.execute(text("SELECT count(*) FROM telephony_secrets")).scalar() == 1
    )  # old secret shredded
    ok = o.post(u(t, f"/providers/{p['id']}/test"), headers=csrf(o)).json()
    assert ok["status"] == "connected" and ok["capabilities"]["outbound_calls"] is True
    assert o.post(u(t, f"/providers/{p['id']}/activate"), headers=csrf(o)).json()["enabled"] is True
    assert (
        o.post(u(t, f"/providers/{p['id']}/disable"), headers=csrf(o)).json()["status"]
        == "disabled"
    )
    # Manager can view, not manage.
    m = tel["manager"]
    assert m.get(u(t, "/providers")).status_code == 200
    assert m.post(u(t, f"/providers/{p['id']}/test"), headers=csrf(m)).status_code == 403
    for path in ("/providers", f"/providers/{p['id']}", f"/providers/{p['id']}/diagnostics"):
        assert TOKEN not in o.get(u(t, path)).text and BAD_TOKEN not in o.get(u(t, path)).text
    audit = {
        e["event_type"]
        for e in o.get(f"/api/v1/tenants/{t}/audit-events?limit=100").json()["events"]
    }
    assert {
        "telephony.provider.created",
        "telephony.provider.tested",
        "telephony.provider.credentials_rotated",
        "telephony.provider.activated",
        "telephony.provider.disabled",
    } <= audit
    assert o.delete(u(t, f"/providers/{p['id']}"), headers=csrf(o)).status_code == 204
    assert db_session.execute(text("SELECT count(*) FROM telephony_secrets")).scalar() == 0
    assert o.get(u(t, "/providers")).json() == []


@pytest.mark.db
def test_number_sync_and_management(tel: dict) -> None:  # type: ignore[type-arg]
    t, o, fake = tel["t"], tel["owner"], tel["fake"]
    p = connected_provider(o, t)
    nums = {n["number"]: n for n in o.get(u(t, "/numbers")).json()}
    assert set(nums) == {FROM, "+14155550101"}
    assert nums["+14155550101"]["capabilities"]["outbound"] is False
    fake.numbers = fake.numbers[:1]  # second number released at Twilio
    o.post(u(t, f"/providers/{p['id']}/numbers/sync"), headers=csrf(o))
    nums = {n["number"]: n for n in o.get(u(t, "/numbers")).json()}
    assert nums["+14155550101"]["status"] == "released" and nums["+14155550101"]["enabled"] is False
    assert (
        o.patch(
            u(t, f"/numbers/{nums['+14155550101']['id']}"), json={"enabled": True}, headers=csrf(o)
        ).json()["error"]["code"]
        == "number_inactive"
    )
    upd = o.patch(
        u(t, f"/numbers/{nums[FROM]['id']}"), json={"display_label": "Sales line"}, headers=csrf(o)
    ).json()
    assert upd["display_label"] == "Sales line"
    # Phase 7: managers place manual calls, so they see full caller numbers.
    unmasked = tel["manager"].get(u(t, "/numbers")).json()
    assert all(not n["masked"] and "•" not in (n["number"] or "") for n in unmasked)


@pytest.mark.db
def test_call_policy_gates(tel: dict) -> None:  # type: ignore[type-arg]
    t, o, m, fake = tel["t"], tel["owner"], tel["manager"], tel["fake"]
    p = connected_provider(o, t)
    num = from_number(o, t)

    def call(**kw: str) -> httpx.Response:
        return o.post(
            u(t, "/calls"),
            json={
                "provider_id": p["id"],
                "from_number_id": num,
                "idempotency_key": uuid.uuid4().hex,
                **kw,
            },
            headers=csrf(o),
        )

    assert call(to="12345").json()["error"]["code"] == "invalid_destination"
    sms_only = next(
        n["id"] for n in o.get(u(t, "/numbers")).json() if n["number"] == "+14155550101"
    )
    blocked = o.post(
        u(t, "/calls"),
        json={
            "provider_id": p["id"],
            "from_number_id": sms_only,
            "to": "+14155550123",
            "idempotency_key": uuid.uuid4().hex,
        },
        headers=csrf(o),
    )
    assert blocked.json()["error"]["code"] == "caller_not_authorized"
    # CRM gates: unknown consent → not eligible; DNC suppressed even when dialled directly.
    lead = o.post(
        f"/api/v1/tenants/{t}/crm/leads",
        json={"first_name": "Lead", "phone": "+14155550124"},
        headers=csrf(o),
    ).json()
    assert call(lead_id=lead["id"]).json()["error"]["code"] == "contact_not_eligible"
    o.post(
        f"/api/v1/tenants/{t}/crm/leads/{lead['id']}/dnc",
        json={"do_not_contact": True, "reason": "Opted out"},
        headers=csrf(o),
    )
    assert call(to="+1 415 555 0124").json()["error"]["code"] == "dnc_suppressed"
    o.post(
        f"/api/v1/tenants/{t}/crm/leads/{lead['id']}/dnc",
        json={"do_not_contact": False, "reason": "Re-opted in writing"},
        headers=csrf(o),
    )
    o.post(
        f"/api/v1/tenants/{t}/crm/leads/{lead['id']}/consent",
        json={"status": "granted", "source": "Signed form"},
        headers=csrf(o),
    )
    ok = call(lead_id=lead["id"])
    assert ok.status_code == 201 and ok.json()["destination"] == "+14155550124"
    # Phase 7: managers place manual calls too (viewers cannot: tests/test_dialer.py).
    assert (
        m.post(
            u(t, "/calls"),
            json={
                "provider_id": p["id"],
                "from_number_id": num,
                "to": "+14155550123",
                "idempotency_key": uuid.uuid4().hex,
            },
            headers=csrf(m),
        ).status_code
        == 201
    )
    # Disabled provider blocks calls.
    o.post(u(t, f"/providers/{p['id']}/disable"), headers=csrf(o))
    assert call(to="+14155550123").json()["error"]["code"] == "provider_not_active"
    assert fake.creates == 2
    audit = [
        e
        for e in o.get(f"/api/v1/tenants/{t}/audit-events?limit=100").json()["events"]
        if e["event_type"] == "telephony.call.blocked"
    ]
    assert {e["details"]["reason"] for e in audit} >= {
        "caller_not_authorized",
        "contact_not_eligible",
        "dnc_suppressed",
        "provider_not_active",
    }


@pytest.mark.db
def test_call_idempotency_ambiguity_and_reconcile(tel: dict, db_session: Session) -> None:  # type: ignore[type-arg]
    t, o, fake = tel["t"], tel["owner"], tel["fake"]
    p = connected_provider(o, t)
    num = from_number(o, t)
    body = {
        "provider_id": p["id"],
        "from_number_id": num,
        "to": "+14155550123",
        "idempotency_key": "req-0001",
    }
    first = o.post(u(t, "/calls"), json=body, headers=csrf(o))
    again = o.post(u(t, "/calls"), json=body, headers=csrf(o))
    assert (
        first.status_code == 201
        and again.status_code == 200
        and first.json()["id"] == again.json()["id"]
    )
    assert (
        first.json()["status"] == "queued" and fake.creates == 1
    )  # never "connected" on acceptance

    fake.create_mode = "timeout"
    amb = o.post(
        u(t, "/calls"),
        json={**body, "idempotency_key": "req-0002", "to": "+14155550125"},
        headers=csrf(o),
    ).json()
    assert (
        amb["status"] == "unknown"
        and amb["provider_status"] == "request_ambiguous"
        and amb["provider_call_id"] is None
    )
    rec = o.post(u(t, f"/calls/{amb['id']}/reconcile"), headers=csrf(o)).json()
    assert rec["provider_call_id"] and rec["status"] == "queued"  # found at the provider and linked

    # Ambiguous with no provider record after the grace period → not placed.
    fake.create_mode = "timeout"
    amb2 = o.post(
        u(t, "/calls"),
        json={**body, "idempotency_key": "req-0003", "to": "+14155550126"},
        headers=csrf(o),
    ).json()
    fake.calls = {k: v for k, v in fake.calls.items() if v["to"] != "+14155550126"}
    db_session.execute(
        text(
            "UPDATE telephony_calls SET start_requested_at = now() - interval '10 minutes' "
            "WHERE id = :i"
        ),
        {"i": amb2["id"]},
    )
    db_session.commit()
    gone = o.post(u(t, f"/calls/{amb2['id']}/reconcile"), headers=csrf(o)).json()
    assert gone["status"] == "failed" and "no record" in gone["error_message"]

    fake.create_mode = "invalid_to"
    bad = o.post(
        u(t, "/calls"),
        json={**body, "idempotency_key": "req-0004", "to": "+14155550127"},
        headers=csrf(o),
    ).json()
    assert bad["status"] == "failed" and bad["error_code"] == "invalid_destination"


def _hook(
    tel: dict, provider_id: str, params: dict[str, str], token: str = TOKEN
) -> httpx.Response:  # type: ignore[type-arg]
    url = f"{PUBLIC_BASE}/api/v1/webhooks/telephony/twilio/{provider_id}"
    return tel["hook"].post(
        f"/api/v1/webhooks/telephony/twilio/{provider_id}",
        content=urlencode(params),
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "X-Twilio-Signature": sign(url, params, token),
        },
    )


@pytest.mark.db
def test_webhooks_signature_dedupe_order_and_replay(tel: dict, db_session: Session) -> None:  # type: ignore[type-arg]
    t, o = tel["t"], tel["owner"]
    p = connected_provider(o, t)
    call = o.post(
        u(t, "/calls"),
        json={
            "provider_id": p["id"],
            "from_number_id": from_number(o, t),
            "to": "+14155550123",
            "idempotency_key": "hook-0001",
        },
        headers=csrf(o),
    ).json()
    sid = call["provider_call_id"]

    def ev(status: str, seq: int, **kw: str) -> dict[str, str]:
        return {
            "CallSid": sid,
            "CallStatus": status,
            "SequenceNumber": str(seq),
            "AccountSid": SID,
            "Timestamp": datetime.now(UTC).strftime("%a, %d %b %Y %H:%M:%S +0000"),
            **kw,
        }

    assert _hook(tel, p["id"], ev("ringing", 1)).status_code == 204
    assert o.get(u(t, f"/calls/{call['id']}")).json()["call"]["status"] == "ringing"
    assert (
        _hook(tel, p["id"], ev("ringing", 1)).status_code == 204
    )  # duplicate: accepted, not reprocessed
    assert _hook(tel, p["id"], ev("in-progress", 2)).status_code == 204
    assert _hook(tel, p["id"], ev("completed", 4, CallDuration="42")).status_code == 204
    assert _hook(tel, p["id"], ev("ringing", 3)).status_code == 204  # late, out of order
    detail = o.get(u(t, f"/calls/{call['id']}")).json()
    c = detail["call"]
    assert (
        c["status"] == "completed"
        and c["duration_seconds"] == 42
        and c["answered_at"]
        and c["terminal"]
    )
    late = [e for e in detail["events"] if e["provider_status"] == "ringing"]
    assert [e["applied"] for e in late] == [True, False]  # recorded but not applied
    assert db_session.execute(text("SELECT count(*) FROM telephony_webhook_events")).scalar() == 4

    # Spoofed / malformed webhooks.
    assert _hook(tel, p["id"], ev("failed", 9), token=BAD_TOKEN).status_code == 403
    assert _hook(tel, str(uuid.uuid4()), ev("failed", 9)).status_code == 404
    assert (
        tel["hook"]
        .post(
            f"/api/v1/webhooks/telephony/twilio/{p['id']}",
            content=json.dumps(ev("failed", 9)),
            headers={"Content-Type": "application/json"},
        )
        .status_code
        == 400
    )
    assert db_session.execute(text("SELECT count(*) FROM telephony_webhook_events")).scalar() == 4
    assert o.get(u(t, f"/calls/{call['id']}")).json()["call"]["status"] == "completed"

    # Event for an unknown call is kept (ignored) and can be replayed by an authorised admin.
    _hook(
        tel, p["id"], {"CallSid": "CA" + "9" * 32, "CallStatus": "ringing", "SequenceNumber": "1"}
    )
    events = o.get(u(t, f"/providers/{p['id']}/events")).json()
    ignored = next(e for e in events if e["processing_status"] == "ignored")
    assert (
        tel["manager"]
        .post(u(t, f"/webhook-events/{ignored['id']}/replay"), headers=csrf(tel["manager"]))
        .status_code
        == 403
    )
    assert o.post(u(t, f"/webhook-events/{ignored['id']}/replay"), headers=csrf(o)).json() == {
        "status": "ignored"
    }
    processed = next(e for e in events if e["processing_status"] == "processed")
    assert (
        o.post(u(t, f"/webhook-events/{processed['id']}/replay"), headers=csrf(o)).json()["error"][
            "code"
        ]
        == "already_processed"
    )
    diag = o.get(u(t, f"/providers/{p['id']}/diagnostics")).json()
    assert (
        diag["webhook_counts"]["processed"] == 4
        and diag["calls_24h"]["completed"] == 1
        and diag["connected_rate_24h"] == 1.0
    )
    assert next(c for c in diag["checks"] if c["key"] == "webhook_url")["ok"] is True


@pytest.mark.db
def test_hangup(tel: dict) -> None:  # type: ignore[type-arg]
    t, o = tel["t"], tel["owner"]
    p = connected_provider(o, t)
    call = o.post(
        u(t, "/calls"),
        json={
            "provider_id": p["id"],
            "from_number_id": from_number(o, t),
            "to": "+14155550123",
            "idempotency_key": "hang-0001",
        },
        headers=csrf(o),
    ).json()
    hung = o.post(u(t, f"/calls/{call['id']}/hangup"), headers=csrf(o)).json()
    assert hung["status"] == "cancelled" and hung["terminal"]
    assert (
        o.post(u(t, f"/calls/{call['id']}/hangup"), headers=csrf(o)).json()["error"]["code"]
        == "call_not_active"
    )


@pytest.mark.db
def test_telephony_tenant_isolation(tel: dict, db_session: Session) -> None:  # type: ignore[type-arg]
    from app.main import create_app

    t, o = tel["t"], tel["owner"]
    p = connected_provider(o, t)
    call = o.post(
        u(t, "/calls"),
        json={
            "provider_id": p["id"],
            "from_number_id": from_number(o, t),
            "to": "+14155550123",
            "idempotency_key": "iso-0001",
        },
        headers=csrf(o),
    ).json()
    num = from_number(o, t)
    with TestClient(create_app(), client=("203.0.113.190", 1)) as b:
        signed_in(b, "tel-b@example.com")
        tb = workspace_id(b, "Tel B", "tel-b")
        for path in (
            "/providers",
            f"/providers/{p['id']}",
            "/numbers",
            f"/numbers/{num}",
            "/calls",
            f"/calls/{call['id']}",
            f"/providers/{p['id']}/diagnostics",
        ):
            assert b.get(u(t, path)).status_code == 404, path
        # A's provider / number / call IDs through B's own workspace.
        assert b.get(u(tb, f"/providers/{p['id']}")).status_code == 404
        assert b.get(u(tb, f"/calls/{call['id']}")).status_code == 404
        assert (
            b.patch(u(tb, f"/numbers/{num}"), json={"enabled": False}, headers=csrf(b)).status_code
            == 404
        )
        res = b.post(
            u(tb, "/calls"),
            json={
                "provider_id": p["id"],
                "from_number_id": num,
                "to": "+14155550123",
                "idempotency_key": "iso-0002",
            },
            headers=csrf(b),
        )
        assert res.status_code == 404
    # RLS at the DB layer for the runtime role.
    from sqlalchemy import create_engine

    from tests.conftest import _sqlalchemy_url

    eng = create_engine(_sqlalchemy_url(_db_url()), connect_args={"options": "-c role=kvl_app"})
    try:
        with eng.begin() as conn:
            for table in (
                "telephony_providers",
                "telephony_secrets",
                "telephony_calls",
                "telephony_webhook_events",
            ):
                assert conn.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0, table  # noqa: S608
    finally:
        eng.dispose()


def _db_url() -> str:
    import os

    return os.environ["KVL_TEST_DATABASE_URL"]


@pytest.mark.db
def test_dashboard_reflects_real_telephony(tel: dict) -> None:  # type: ignore[type-arg]
    t, o = tel["t"], tel["owner"]
    health = {
        i["key"]: i for i in o.get(f"/api/v1/tenants/{t}/dashboard/system-health").json()["items"]
    }
    assert health["telephony"]["status"] == "not_configured"
    p = connected_provider(o, t)
    o.post(
        u(t, "/calls"),
        json={
            "provider_id": p["id"],
            "from_number_id": from_number(o, t),
            "to": "+14155550123",
            "idempotency_key": "dash-0001",
        },
        headers=csrf(o),
    )
    health = {
        i["key"]: i for i in o.get(f"/api/v1/tenants/{t}/dashboard/system-health").json()["items"]
    }
    assert health["telephony"]["status"] == "operational"
    ov = {k["key"]: k for k in o.get(f"/api/v1/tenants/{t}/dashboard/overview").json()["kpis"]}
    assert ov["calls_initiated"]["status"] == "ok" and ov["calls_initiated"]["value"] == 1
    assert ov["calls_connected"]["value"] == 0
    live = o.get(f"/api/v1/tenants/{t}/dashboard/live-calls").json()
    assert live["available"] is True and len(live["items"]) == 1


def test_production_requires_encryption_keys() -> None:
    from pydantic import ValidationError

    from app.core.config import Settings

    base: dict[str, object] = {
        "app_env": "production",
        "database_url": "postgresql://u:p@db/x",
        "cors_origins": ["https://app.example.com"],
        "session_cookie_secure": True,
        "web_base_url": "https://app.example.com",
        "smtp_security": "starttls",
        "public_api_base_url": "https://api.example.com",
        "mfa_encryption_keys": Fernet.generate_key().decode(),
    }
    with pytest.raises(ValidationError, match="TELEPHONY_ENCRYPTION_KEYS"):
        Settings(**base)  # type: ignore[arg-type]
    Settings(**{**base, "telephony_encryption_keys": Fernet.generate_key().decode()})  # type: ignore[arg-type]
    with pytest.raises(ValidationError, match="overrides"):
        Settings(
            **{
                **base,
                "telephony_encryption_keys": Fernet.generate_key().decode(),
                "telephony_twilio_api_base": "http://evil",
            }
        )  # type: ignore[arg-type]


def test_secret_key_rotation(monkeypatch: pytest.MonkeyPatch) -> None:
    from cryptography.fernet import MultiFernet

    from app.core.config import get_settings
    from app.services.telephony import secrets as vault

    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@localhost/x")
    monkeypatch.setenv("TELEPHONY_ENCRYPTION_KEYS", old)
    get_settings.cache_clear()
    token = vault._box().encrypt(b'{"auth_token":"x"}')
    monkeypatch.setenv("TELEPHONY_ENCRYPTION_KEYS", f"{new},{old}")
    get_settings.cache_clear()
    box: MultiFernet = vault._box()
    assert box.decrypt(token) == b'{"auth_token":"x"}'  # old ciphertext still readable
    rotated = box.rotate(token)
    assert (
        Fernet(new.encode()).decrypt(rotated) == b'{"auth_token":"x"}'
    )  # re-encrypted under the new key


# ------------------------------------------------------------------ reliability, retention, audit


def _placed_call(tel: dict, key: str) -> tuple[dict, dict]:  # type: ignore[type-arg]
    t, o = tel["t"], tel["owner"]
    p = connected_provider(o, t)
    call = o.post(
        u(t, "/calls"),
        json={
            "provider_id": p["id"],
            "from_number_id": from_number(o, t),
            "to": "+14155550123",
            "idempotency_key": key,
        },
        headers=csrf(o),
    ).json()
    return p, call


@pytest.mark.db
def test_webhook_bounded_retry_dead_letter_and_recovery(
    tel: dict,  # type: ignore[type-arg]
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.telephony import service as svc

    t, o = tel["t"], tel["owner"]
    p, call = _placed_call(tel, "retry-0001")
    sid = call["provider_call_id"]
    monkeypatch.setattr(svc, "RETRY_BACKOFF_S", (0.0, 0.0))
    calls_made = len(tel["fake"].calls) if hasattr(tel["fake"], "calls") else None

    def boom(*_a: Any, **_k: Any) -> bool:
        raise RuntimeError("simulated processing failure")

    # Queue/processing failure: retried at most MAX_PROCESS_ATTEMPTS times, then dead-lettered.
    monkeypatch.setattr(svc, "_apply", boom)
    ev = {"CallSid": sid, "CallStatus": "ringing", "SequenceNumber": "1", "AccountSid": SID}
    assert _hook(tel, p["id"], ev).status_code == 204
    events = o.get(u(t, f"/providers/{p['id']}/events")).json()
    failed = next(e for e in events if e["processing_status"] == "failed")
    assert failed["attempt_count"] == svc.MAX_PROCESS_ATTEMPTS
    assert "Retries exhausted" in failed["last_error"]
    assert "simulated" not in failed["last_error"]  # safe message only
    assert o.get(u(t, f"/calls/{call['id']}")).json()["call"]["status"] != "ringing"
    diag = o.get(u(t, f"/providers/{p['id']}/diagnostics")).json()
    assert next(c for c in diag["checks"] if c["key"] == "webhooks")["ok"] is False
    if calls_made is not None:  # retries never contact the provider (no duplicate calls)
        assert len(tel["fake"].calls) == calls_made

    # The recovery sweep skips dead-lettered events; an authorised replay recovers it.
    monkeypatch.undo()
    db = _app_session()
    try:
        assert svc.process_pending(db, stale_after=svc.timedelta(0)) == {}
    finally:
        db.close()
    assert o.post(u(t, f"/webhook-events/{failed['id']}/replay"), headers=csrf(o)).json() == {
        "status": "processed"
    }
    assert o.get(u(t, f"/calls/{call['id']}")).json()["call"]["status"] == "ringing"
    diag = o.get(u(t, f"/providers/{p['id']}/diagnostics")).json()
    assert next(c for c in diag["checks"] if c["key"] == "webhooks")["ok"] is True


def _app_session() -> Session:
    from app.db.session import _session_factory

    return _session_factory()()


@pytest.mark.db
def test_stuck_events_recovered_by_sweep(
    tel: dict,  # type: ignore[type-arg]
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.telephony import service as svc

    t, o = tel["t"], tel["owner"]
    p, call = _placed_call(tel, "sweep-0001")
    # Worker dies after the event is persisted, before processing.
    monkeypatch.setattr(svc, "process_in_background", lambda *_a, **_k: None)
    ev = {
        "CallSid": call["provider_call_id"],
        "CallStatus": "in-progress",
        "SequenceNumber": "2",
        "AccountSid": SID,
    }
    assert _hook(tel, p["id"], ev).status_code == 204
    monkeypatch.undo()
    assert [e["processing_status"] for e in o.get(u(t, f"/providers/{p['id']}/events")).json()] == [
        "received"
    ]
    db = _app_session()
    try:
        assert svc.process_pending(db) == {}  # too fresh: the live worker may still own it
        db_session.execute(
            text("UPDATE telephony_webhook_events SET received_at = now() - interval '10 minutes'")
        )
        db_session.commit()
        assert svc.process_pending(db) == {"processed": 1}
        assert svc.process_pending(db) == {}  # idempotent
    finally:
        db.close()
    assert o.get(u(t, f"/calls/{call['id']}")).json()["call"]["status"] == "in_progress"


@pytest.mark.db
def test_webhook_payload_retention_purge(tel: dict, db_session: Session) -> None:  # type: ignore[type-arg]
    from app.cli import main as cli
    from app.services.telephony import service as svc

    t, o = tel["t"], tel["owner"]
    p, call = _placed_call(tel, "purge-0001")
    for seq, status in ((1, "ringing"), (2, "completed")):
        _hook(
            tel,
            p["id"],
            {
                "CallSid": call["provider_call_id"],
                "CallStatus": status,
                "SequenceNumber": str(seq),
                "AccountSid": SID,
            },
        )
    db_session.execute(
        text(
            "UPDATE telephony_webhook_events SET received_at = now() - interval '40 days' "
            "WHERE payload_redacted->>'SequenceNumber' = '1'"
        )
    )
    db_session.commit()
    db = _app_session()
    try:
        with pytest.raises(ValueError):
            svc.purge_webhook_events(db, older_than_days=0)
        assert svc.purge_webhook_events(db, older_than_days=30) == 1
    finally:
        db.close()
    assert cli(["telephony-purge-events", "--days", "30"]) == 0
    assert db_session.execute(text("SELECT count(*) FROM telephony_webhook_events")).scalar() == 1
    # The call record and its normalised timeline are untouched by retention.
    detail = o.get(u(t, f"/calls/{call['id']}")).json()
    assert detail["call"]["status"] == "completed"
    assert any(e["provider_status"] == "ringing" for e in detail["events"])


@pytest.mark.db
def test_provider_audit_history(tel: dict) -> None:  # type: ignore[type-arg]
    t, o, m = tel["t"], tel["owner"], tel["manager"]
    p = connected_provider(o, t)
    o.post(
        u(t, f"/providers/{p['id']}/rotate-credentials"),
        json={"config": {"account_sid": SID, "auth_token": TOKEN}},
        headers=csrf(o),
    )
    audit = o.get(u(t, f"/providers/{p['id']}/audit")).json()
    types = [a["event_type"] for a in audit]
    assert types[0] == "telephony.provider.credentials_rotated"  # newest first
    assert {
        "telephony.provider.created",
        "telephony.provider.tested",
        "telephony.provider.activated",
    } <= set(types)
    assert all(a["actor_name"] for a in audit)
    assert TOKEN not in json.dumps(audit)  # credential values are never audited
    assert m.get(u(t, f"/providers/{p['id']}/audit")).status_code == 200  # read-only role
    assert o.get(u(t, f"/providers/{uuid.uuid4()}/audit")).status_code == 404


def test_logs_mask_phone_numbers() -> None:
    import logging

    from app.core.logging import JsonFormatter, mask_phones

    assert mask_phones("dialing +14155550123 now") == "dialing +14•••••••23 now"
    assert mask_phones("tz 2026-11-30T10:00:00+05:30") == "tz 2026-11-30T10:00:00+05:30"
    record = logging.makeLogRecord(
        {"msg": "call to %s", "args": ("+919876543210",), "destination": "+919876543210"}
    )
    out = json.loads(JsonFormatter("api").format(record))
    assert out["event"] == "call to +91••••••••10"
    assert out["destination"] == "+91••••••••10"


@pytest.mark.db
def test_reencrypt_all_rotates_stored_credentials_per_tenant(
    tel: dict,  # type: ignore[type-arg]
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import os

    from app.cli import main as cli
    from app.core.config import get_settings

    t, o = tel["t"], tel["owner"]
    p = connected_provider(o, t)
    old = os.environ["TELEPHONY_ENCRYPTION_KEYS"]
    new = Fernet.generate_key().decode()
    monkeypatch.setenv("TELEPHONY_ENCRYPTION_KEYS", f"{new},{old}")
    get_settings.cache_clear()
    assert cli(["telephony-reencrypt-secrets"]) == 0
    stored = db_session.execute(text("SELECT ciphertext FROM telephony_secrets")).scalars().all()
    assert stored
    for token in stored:  # every credential now decrypts with the new key alone
        assert TOKEN in Fernet(new.encode()).decrypt(bytes(token)).decode()
    # Retire the old key: the provider still works.
    monkeypatch.setenv("TELEPHONY_ENCRYPTION_KEYS", new)
    get_settings.cache_clear()
    retest = o.post(u(t, f"/providers/{p['id']}/test"), headers=csrf(o))
    assert retest.json()["status"] == "connected"


def test_adapter_reads_retry_bounded_and_auth_errors_normalised() -> None:
    fake = FakeTwilio(outage=True)
    with pytest.raises(ProviderError) as exc:
        adapter(fake).get_call_status("CA" + "1" * 32)
    assert exc.value.code == "unavailable"
    assert fake.requests == 3  # 1 + 2 bounded retries, never unbounded
    with pytest.raises(ProviderError) as auth:
        adapter(FakeTwilio(), token=BAD_TOKEN).validate_credentials()
    assert auth.value.code == "auth_failed" and auth.value.ambiguous is False


@pytest.mark.db
def test_call_rate_limit_capability_and_circuit_breaker(
    tel: dict,  # type: ignore[type-arg]
    db_session: Session,
) -> None:
    from app.services.telephony import circuit

    t, o = tel["t"], tel["owner"]
    p = connected_provider(o, t)
    num = from_number(o, t)

    def place(key: str, to: str = "+14155550123") -> httpx.Response:
        return o.post(
            u(t, "/calls"),
            json={"provider_id": p["id"], "from_number_id": num, "to": to, "idempotency_key": key},
            headers=csrf(o),
        )

    # Provider outage: repeated failures open the circuit → fail fast, provider not contacted.
    for _ in range(circuit.FAILURE_THRESHOLD):
        circuit.record_failure(uuid.UUID(p["id"]))
    before = tel["fake"].creates
    blocked = place("circuit-0001")
    assert blocked.status_code == 422 and blocked.json()["error"]["code"] == "provider_unavailable"
    assert tel["fake"].creates == before
    circuit.reset_all()

    # Capability gate: a provider that does not report outbound calls cannot place calls.
    db_session.execute(
        text(
            "UPDATE telephony_providers SET capabilities = capabilities || "
            "'{\"outbound_calls\": false}'::jsonb WHERE id = :p"
        ),
        {"p": p["id"]},
    )
    db_session.commit()
    gated = place("capab-0001")
    assert gated.json()["error"]["code"] == "capability_unsupported"
    db_session.execute(
        text(
            "UPDATE telephony_providers SET capabilities = capabilities || "
            "'{\"outbound_calls\": true}'::jsonb WHERE id = :p"
        ),
        {"p": p["id"]},
    )
    db_session.commit()

    # Per-user call rate limit. Blocked attempts above also counted.
    from app.core.rate_limit import RULES

    used = 2
    for i in range(RULES["telephony_call_user"].limit - used):
        assert place(f"rate-{i:04d}", f"+1415556{i:04d}").status_code == 201
    limited = place("rate-overflow")
    assert limited.status_code == 429 and limited.json()["error"]["code"] == "rate_limited"
    # A retry with an already-used key is answered from the record, not rate limited.
    assert place("rate-0000", "+14155560000").status_code in (200, 201)
