"""Phase 7 manual dialer (spec §22): destination validation, config/default selection,
phone-bridge and softphone call flows (agent leg + customer leg webhooks), hangup and
reconcile, notes/outcomes/follow-ups, favorites, permissions, visibility and tenant
isolation. Twilio is emulated (tests/test_telephony.FakeTwilio); no network is used."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlencode

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.telephony.adapters.twilio import access_token, dial_twiml
from tests.auth_helpers import csrf, invite_and_accept, signed_in, workspace_id
from tests.test_telephony import (
    FROM,
    PUBLIC_BASE,
    SID,
    FakeTwilio,
    connected_provider,
    from_number,
    sign,
    u,
)

CUSTOMER = "+14155550123"
AGENT_PHONE = "+14155550199"


class DialerTwilio(FakeTwilio):
    """FakeTwilio + API keys, TwiML Apps and child-call lookup (bridge/softphone)."""

    def __init__(self) -> None:
        super().__init__()
        self.children: dict[str, list[dict[str, Any]]] = {}
        self.keys: dict[str, str] = {}
        self.apps: dict[str, dict[str, str]] = {}
        self.last_create: dict[str, list[str]] = {}

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.split(f"/Accounts/{SID}", 1)[-1]
        if path == "/Keys.json" and request.method == "POST":
            sid = "SK" + uuid.uuid4().hex
            self.keys[sid] = "k" * 32
            return httpx.Response(201, json={"sid": sid, "secret": self.keys[sid]})
        if path == "/Applications.json" and request.method == "POST":
            sid = "AP" + uuid.uuid4().hex
            form = parse_qs(request.content.decode())
            self.apps[sid] = {k: v[0] for k, v in form.items()}
            return httpx.Response(201, json={"sid": sid})
        if request.method == "DELETE":
            kind, sid = path.strip("/").split("/")[0], path.split("/")[-1].removesuffix(".json")
            (self.keys if kind == "Keys" else self.apps).pop(sid, None)
            return httpx.Response(204)
        if path == "/Calls.json" and request.method == "GET":
            parent = request.url.params.get("ParentCallSid")
            if parent:
                return httpx.Response(200, json={"calls": self.children.get(parent, [])})
        if path == "/Calls.json" and request.method == "POST":
            self.last_create = parse_qs(request.content.decode())
        return super().handler(request)


@pytest.fixture
def dial(auth_env: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, Any]]:
    from app.core.config import get_settings
    from app.main import create_app
    from app.services.telephony import circuit, registry

    monkeypatch.setenv("TELEPHONY_ENCRYPTION_KEYS", Fernet.generate_key().decode())
    monkeypatch.setenv("PUBLIC_API_BASE_URL", PUBLIC_BASE)
    get_settings.cache_clear()
    fake = DialerTwilio()
    registry._TEST_TRANSPORT["twilio"] = httpx.MockTransport(fake.handler)
    circuit.reset_all()
    app = create_app()
    clients = {
        name: TestClient(app, client=(f"203.0.113.{190 + i}", 1))
        for i, name in enumerate(("owner", "manager", "agent", "agent2", "viewer", "hook"))
    }
    for c in clients.values():
        c.__enter__()
    try:
        for name in ("owner", "manager", "agent", "agent2", "viewer"):
            signed_in(clients[name], f"dial-{name}@example.com")
        t = workspace_id(clients["owner"], "Dial Co", "dial-co")
        for name in ("manager", "agent", "agent2", "viewer"):
            role = "agent" if name.startswith("agent") else name
            invite_and_accept(clients["owner"], clients[name], t, f"dial-{name}@example.com", role)
        p = connected_provider(clients["owner"], t)
        yield {"t": t, "fake": fake, "p": p, "num": from_number(clients["owner"], t), **clients}
    finally:
        registry._TEST_TRANSPORT["twilio"] = None
        for c in clients.values():
            c.__exit__(None, None, None)


def d(t: str, path: str) -> str:
    return f"/api/v1/tenants/{t}/dialer{path}"


def hook(dial: dict[str, Any], params: dict[str, str], suffix: str = "") -> httpx.Response:
    path = f"/api/v1/webhooks/telephony/twilio/{dial['p']['id']}{suffix}"
    return dial["hook"].post(
        path,
        content=urlencode(params),
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "X-Twilio-Signature": sign(f"{PUBLIC_BASE}{path}", params),
        },
    )


def status(sid: str, st: str, seq: int, **kw: str) -> dict[str, str]:
    return {
        "CallSid": sid,
        "CallStatus": st,
        "SequenceNumber": str(seq),
        "AccountSid": SID,
        "Timestamp": datetime.now(UTC).strftime("%a, %d %b %Y %H:%M:%S +0000"),
        **kw,
    }


def place(c: TestClient, dial: dict[str, Any], **kw: Any) -> httpx.Response:
    body = {
        "channel": "phone_bridge",
        "provider_id": dial["p"]["id"],
        "from_number_id": dial["num"],
        "idempotency_key": uuid.uuid4().hex,
        **kw,
    }
    return c.post(d(dial["t"], "/calls"), json=body, headers=csrf(c))


def set_bridge(c: TestClient, t: str, phone: str = AGENT_PHONE) -> httpx.Response:
    return c.put(d(t, "/settings"), json={"bridge_phone": phone}, headers=csrf(c))


def lead(o: TestClient, t: str, phone: str, consent: bool) -> dict[str, Any]:
    row = o.post(
        f"/api/v1/tenants/{t}/crm/leads",
        json={"first_name": "Asha", "last_name": "Rao", "phone": phone},
        headers=csrf(o),
    ).json()
    if consent:
        o.post(
            f"/api/v1/tenants/{t}/crm/leads/{row['id']}/consent",
            json={"status": "granted", "source": "Signed form"},
            headers=csrf(o),
        )
    return row  # type: ignore[no-any-return]


# ------------------------------------------------------------------ unit


def test_access_token_is_signed_outgoing_only_jwt() -> None:
    tok = access_token(
        account_sid=SID,
        api_key_sid="SK1",
        api_key_secret="secret",
        app_sid="AP1",
        identity="kvl_abc",
        ttl_s=600,
        now=1_000,
    )
    head, body, sig = tok.split(".")
    pad = lambda s: s + "=" * (-len(s) % 4)  # noqa: E731
    payload = json.loads(base64.urlsafe_b64decode(pad(body)))
    assert json.loads(base64.urlsafe_b64decode(pad(head)))["cty"] == "twilio-fpa;v=1"
    assert payload["iss"] == "SK1" and payload["sub"] == SID and payload["exp"] == 1_600
    assert payload["grants"] == {
        "identity": "kvl_abc",
        "voice": {"incoming": {"allow": False}, "outgoing": {"application_sid": "AP1"}},
    }
    expected = hmac.new(b"secret", f"{head}.{body}".encode(), hashlib.sha256).digest()
    assert base64.urlsafe_b64decode(pad(sig)) == expected


def test_dial_twiml_escapes_and_reports_customer_leg() -> None:
    xml = dial_twiml(caller_id=FROM, to_e164=CUSTOMER, status_callback_url="https://x/cb?a=1&b=2")
    assert f'callerId="{FROM}"' in xml and f">{CUSTOMER}</Number>" in xml
    assert 'statusCallback="https://x/cb?a=1&amp;b=2"' in xml
    assert 'statusCallbackEvent="initiated ringing answered completed"' in xml


# ------------------------------------------------------------------ validation & config


@pytest.mark.db
def test_destination_validation_is_region_aware(dial: dict[str, Any]) -> None:
    t, a = dial["t"], dial["agent"]

    def v(dest: str, region: str | None = None) -> dict[str, Any]:
        body = {"destination": dest, **({"region": region} if region else {})}
        return a.post(d(t, "/validate-destination"), json=body, headers=csrf(a)).json()  # type: ignore[no-any-return]

    india = v("98765 43210")  # workspace locale en-IN → region IN, never guessed otherwise
    assert india["valid"] and india["e164"] == "+919876543210" and india["region"] == "IN"
    us = v("(415) 555-0123", "US")
    assert us["e164"] == CUSTOMER and us["international"] == "+1 415-555-0123"
    assert v("+1 415 555 0123")["e164"] == CUSTOMER
    assert not v("12345")["valid"]
    assert "in-call tones" in v("*123#")["reason"]
    assert v("")["reason"] == "Enter a number."
    lead(dial["owner"], t, CUSTOMER, consent=False)
    match = v(CUSTOMER)["lead"]
    assert match["name"] == "Asha Rao" and match["eligibility"] != "eligible"


@pytest.mark.db
def test_config_channels_and_default_selection(dial: dict[str, Any]) -> None:
    t, a = dial["t"], dial["agent"]
    cfg = a.get(d(t, "/config")).json()
    assert cfg["default_provider_id"] == dial["p"]["id"]  # the only usable pair is preselected
    assert cfg["default_number_id"] == dial["num"]
    nums = {n["number"]: n for n in cfg["providers"][0]["numbers"]}
    assert nums[FROM]["usable"] and not nums["+14155550101"]["usable"]
    assert cfg["channels"]["phone_bridge"] == {
        "available": False,
        "reason": "Add your bridge phone number in dialer settings.",
    }
    assert not cfg["channels"]["softphone"]["available"] and cfg["default_channel"] is None

    bad = set_bridge(a, t, "12")
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "invalid_field"
    cfg = set_bridge(a, t).json()
    assert cfg["settings"]["bridge_phone"] == AGENT_PHONE
    assert cfg["channels"]["phone_bridge"]["available"] and cfg["default_channel"] == "phone_bridge"
    # Settings are per user.
    assert dial["agent2"].get(d(t, "/config")).json()["settings"]["bridge_phone"] is None
    # A do-not-contact lead's number can't be a bridge phone.
    dnc = lead(dial["owner"], t, "+14155550177", consent=False)
    dial["owner"].post(
        f"/api/v1/tenants/{t}/crm/leads/{dnc['id']}/dnc",
        json={"do_not_contact": True, "reason": "Opted out"},
        headers=csrf(dial["owner"]),
    )
    assert set_bridge(a, t, "+14155550177").json()["error"]["code"] == "invalid_bridge_phone"


# ------------------------------------------------------------------ phone bridge


@pytest.mark.db
def test_phone_bridge_call_tracks_customer_leg(dial: dict[str, Any], db_session: Session) -> None:
    t, a, fake = dial["t"], dial["agent"], dial["fake"]
    assert place(a, dial, to=CUSTOMER).json()["error"]["code"] == "bridge_phone_missing"
    set_bridge(a, t)
    assert place(a, dial, to=AGENT_PHONE).json()["error"]["code"] == "invalid_bridge_phone"
    person = lead(dial["owner"], t, CUSTOMER, consent=True)

    res = place(a, dial, lead_id=person["id"])
    assert res.status_code == 201, res.text
    detail = res.json()
    call = detail["call"]
    # The provider rings the agent first; the customer is dialled from TwiML on answer.
    assert fake.last_create["To"] == [AGENT_PHONE] and fake.last_create["From"] == [FROM]
    assert "<Number" in fake.last_create["Twiml"][0] and CUSTOMER in fake.last_create["Twiml"][0]
    assert call["channel"] == "phone_bridge" and call["status"] == "initiating"
    assert call["agent_leg_status"] == "queued" and call["lead_name"] == "Asha Rao"
    parent = call["provider_call_id"]

    # Agent leg answering does not make the customer "connected".
    assert hook(dial, status(parent, "ringing", 1)).status_code == 204
    assert hook(dial, status(parent, "in-progress", 2)).status_code == 204
    c = a.get(d(t, f"/calls/{call['id']}")).json()["call"]
    assert c["status"] == "initiating" and c["agent_leg_status"] == "in_progress"

    child = "CA" + "c" * 32
    for seq, st in ((1, "initiated"), (2, "ringing"), (3, "in-progress")):
        hook(dial, status(child, st, seq, ParentCallSid=parent))
    c = a.get(d(t, f"/calls/{call['id']}")).json()["call"]
    assert c["status"] == "in_progress" and c["answered_at"]
    hook(dial, status(child, "completed", 4, ParentCallSid=parent, CallDuration="61"))
    hook(dial, status(parent, "completed", 3))
    c = a.get(d(t, f"/calls/{call['id']}")).json()["call"]
    assert c["status"] == "completed" and c["duration_seconds"] == 61 and c["terminal"]
    # A second, unexpected customer leg is ignored (no state change).
    hook(dial, status("CA" + "d" * 32, "busy", 1, ParentCallSid=parent))
    assert a.get(d(t, f"/calls/{call['id']}")).json()["call"]["status"] == "completed"

    # CRM timeline references the call (placed + ended), nothing duplicated.
    events = [
        r[0]
        for r in db_session.execute(
            text("SELECT event_type FROM lead_activity_events WHERE lead_id = :l"),
            {"l": person["id"]},
        )
    ]
    assert {"call.placed", "call.ended"} <= set(events)
    assert a.get(d(t, "/active-call")).json() is None


@pytest.mark.db
def test_bridge_agent_no_answer_cancels_and_hangup_reconcile(dial: dict[str, Any]) -> None:
    t, a, fake = dial["t"], dial["agent"], dial["fake"]
    set_bridge(a, t)
    call = place(a, dial, to=CUSTOMER).json()["call"]
    parent = call["provider_call_id"]
    assert a.get(d(t, "/active-call")).json()["call"]["id"] == call["id"]
    hook(dial, status(parent, "no-answer", 1))
    c = a.get(d(t, f"/calls/{call['id']}")).json()["call"]
    assert c["status"] == "cancelled"
    assert c["error_message"] == "Your phone did not answer, so the customer was not called."

    # Hangup ends the agent leg; with no customer leg the call is cancelled.
    call2 = place(a, dial, to="+14155550124").json()["call"]
    hung = a.post(d(t, f"/calls/{call2['id']}/hangup"), headers=csrf(a)).json()
    assert hung["call"]["status"] == "cancelled" and hung["call"]["agent_leg_status"] == "cancelled"
    assert fake.calls[call2["provider_call_id"]]["status"] == "canceled"

    # Reconcile (missing webhooks): reads the agent leg and its child from the provider.
    call3 = place(a, dial, to="+14155550125").json()["call"]
    p3 = call3["provider_call_id"]
    fake.calls[p3]["status"] = "completed"
    fake.children[p3] = [
        {
            "sid": "CA" + "e" * 32,
            "status": "completed",
            "to": "+14155550125",
            "from": FROM,
            "duration": "30",
            "date_created": None,
            "start_time": None,
            "end_time": None,
        }
    ]
    rec = a.post(d(t, f"/calls/{call3['id']}/reconcile"), headers=csrf(a)).json()["call"]
    assert rec["status"] == "completed" and rec["duration_seconds"] == 30


@pytest.mark.db
def test_manual_number_follows_lead_eligibility(dial: dict[str, Any]) -> None:
    t, a, o = dial["t"], dial["agent"], dial["owner"]
    set_bridge(a, t)
    lead(o, t, CUSTOMER, consent=False)
    blocked = place(a, dial, to="+1 (415) 555-0123")
    assert blocked.json()["error"]["code"] == "contact_not_eligible"
    eligible = lead(o, t, "+14155550126", consent=True)
    ok = place(a, dial, to="+1 415 555 0126").json()["call"]
    assert ok["lead_id"] == eligible["id"]  # linked for the CRM timeline
    free = place(a, dial, to="+14155550127").json()["call"]  # not in the CRM
    assert free["lead_id"] is None and free["status"] == "initiating"


# ------------------------------------------------------------------ softphone


@pytest.mark.db
def test_softphone_enable_token_voice_webhook(dial: dict[str, Any]) -> None:
    t, a, o, fake = dial["t"], dial["agent"], dial["owner"], dial["fake"]
    pid = dial["p"]["id"]
    assert place(a, dial, channel="softphone", to=CUSTOMER).json()["error"]["code"] == (
        "softphone_not_configured"
    )
    assert a.post(u(t, f"/providers/{pid}/softphone/enable"), headers=csrf(a)).status_code == 403
    p = o.post(u(t, f"/providers/{pid}/softphone/enable"), headers=csrf(o)).json()
    sp = p["config_public"]["softphone"]
    app = fake.apps[sp["app_sid"]]
    assert app["VoiceUrl"] == f"{PUBLIC_BASE}/api/v1/webhooks/telephony/twilio/{pid}/voice"
    assert "secret" not in json.dumps(p) and "k" * 32 not in json.dumps(p)
    assert a.get(d(t, "/config")).json()["channels"]["softphone"]["available"]

    tok = a.post(d(t, f"/softphone/token?provider_id={pid}"), headers=csrf(a)).json()
    me = a.get("/api/v1/auth/me").json()["user"]["id"]
    assert tok["identity"] == f"kvl_{uuid.UUID(me).hex}"
    assert (
        dial["viewer"]
        .post(d(t, f"/softphone/token?provider_id={pid}"), headers=csrf(dial["viewer"]))
        .status_code
        == 403
    )

    creates = fake.creates
    call = place(a, dial, channel="softphone", to=CUSTOMER).json()["call"]
    assert call["status"] == "created" and fake.creates == creates  # provider not contacted
    voice = {"CallSid": "CA" + "f" * 32, "AccountSid": SID, "CallStatus": "ringing"}

    def ask(**kw: str) -> httpx.Response:
        return hook(dial, {**voice, **kw}, "/voice")

    spoof = dial["hook"].post(
        f"/api/v1/webhooks/telephony/twilio/{pid}/voice",
        content=urlencode({**voice, "call_id": call["id"]}),
        headers={"Content-Type": "application/x-www-form-urlencoded", "X-Twilio-Signature": "x"},
    )
    assert spoof.status_code == 403
    other = dial["agent2"].get("/api/v1/auth/me").json()["user"]["id"]
    wrong = ask(call_id=call["id"], From=f"client:kvl_{uuid.UUID(other).hex}")
    assert "could not be authorised" in wrong.text
    ok = ask(call_id=call["id"], From=f"client:{tok['identity']}")
    assert ok.headers["content-type"].startswith("application/xml")
    assert f">{CUSTOMER}</Number>" in ok.text and f'callerId="{FROM}"' in ok.text
    again = ask(call_id=call["id"], From=f"client:{tok['identity']}")
    assert "could not be authorised" in again.text  # one call, one connection

    hook(dial, status("CA" + "1" * 32, "in-progress", 1, ParentCallSid=voice["CallSid"]))
    c = a.get(d(t, f"/calls/{call['id']}")).json()["call"]
    assert c["status"] == "in_progress" and c["agent_leg_status"] == "in_progress"

    # Never-connected softphone call: hangup just cancels it locally.
    pending = place(a, dial, channel="softphone", to="+14155550128").json()["call"]
    hung = a.post(d(t, f"/calls/{pending['id']}/hangup"), headers=csrf(a)).json()["call"]
    assert hung["status"] == "cancelled"

    off = o.post(u(t, f"/providers/{pid}/softphone/disable"), headers=csrf(o)).json()
    assert "softphone" not in off["config_public"] and not fake.apps and not fake.keys


# ------------------------------------------------------------------ notes, outcomes, follow-ups


@pytest.mark.db
def test_notes_disposition_follow_up(dial: dict[str, Any], db_session: Session) -> None:
    t, a, a2, m = dial["t"], dial["agent"], dial["agent2"], dial["manager"]
    set_bridge(a, t)
    person = lead(dial["owner"], t, CUSTOMER, consent=True)
    call = place(a, dial, lead_id=person["id"]).json()["call"]
    cid = call["id"]

    note = a.post(
        d(t, f"/calls/{cid}/notes"), json={"body": " Asked for pricing "}, headers=csrf(a)
    )
    assert note.status_code == 201 and note.json()["body"] == "Asked for pricing"
    nid = note.json()["id"]
    assert note.json()["can_edit"]
    assert (
        a.post(d(t, f"/calls/{cid}/notes"), json={"body": "x" * 2001}, headers=csrf(a)).status_code
        == 422
    )
    # Other agents can't even see the call; managers can edit anyone's notes.
    assert a2.get(d(t, f"/calls/{cid}")).status_code == 404
    edited = m.patch(
        d(t, f"/calls/{cid}/notes/{nid}"), json={"body": "Wants a demo"}, headers=csrf(m)
    )
    assert edited.status_code == 200 and edited.json()["edited_at"]

    bad = a.put(d(t, f"/calls/{cid}/disposition"), json={"code": "maybe"}, headers=csrf(a))
    assert bad.status_code == 422
    disp = a.put(
        d(t, f"/calls/{cid}/disposition"),
        json={"code": "callback_requested", "note": "Call back after 5"},
        headers=csrf(a),
    ).json()
    assert disp["code"] == "callback_requested"
    a.put(d(t, f"/calls/{cid}/disposition"), json={"code": "qualified"}, headers=csrf(a))

    past = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    assert (
        a.post(
            d(t, f"/calls/{cid}/follow-ups"),
            json={"follow_up_at": past, "timezone": "Asia/Kolkata"},
            headers=csrf(a),
        ).json()["error"]["code"]
        == "invalid_follow_up"
    )
    assert (
        a.post(
            d(t, f"/calls/{cid}/follow-ups"),
            json={"follow_up_at": "2030-01-01T10:00:00+05:30", "timezone": "Mars/Base"},
            headers=csrf(a),
        ).json()["error"]["code"]
        == "invalid_follow_up"
    )
    when = (datetime.now(UTC) + timedelta(days=1)).replace(microsecond=0)
    fu = a.post(
        d(t, f"/calls/{cid}/follow-ups"),
        json={
            "follow_up_at": when.astimezone().isoformat(),
            "timezone": "Asia/Kolkata",
            "note": "Send quote",
        },
        headers=csrf(a),
    ).json()
    assert datetime.fromisoformat(fu["follow_up_at"]) == when and fu["status"] == "pending"
    crm_lead = dial["owner"].get(f"/api/v1/tenants/{t}/crm/leads/{person['id']}").json()
    assert datetime.fromisoformat(crm_lead["next_action_at"]) == when
    a.patch(d(t, f"/calls/{cid}/follow-ups/{fu['id']}"), json={"status": "done"}, headers=csrf(a))
    crm_lead = dial["owner"].get(f"/api/v1/tenants/{t}/crm/leads/{person['id']}").json()
    assert crm_lead["next_action_at"] is None

    detail = a.get(d(t, f"/calls/{cid}")).json()
    assert detail["disposition"]["code"] == "qualified" and len(detail["notes"]) == 1
    assert detail["follow_ups"][0]["status"] == "done" and detail["lead"]["name"] == "Asha Rao"
    listed = a.get(d(t, "/calls")).json()["items"][0]
    assert listed["disposition"] == "qualified" and listed["note_count"] == 1
    audit = {r[0] for r in db_session.execute(text("SELECT event_type FROM tenant_audit_events"))}
    assert {
        "dialer.note.created",
        "dialer.note.updated",
        "dialer.disposition.saved",
        "dialer.follow_up.created",
        "dialer.follow_up.updated",
    } <= audit
    assert not any(
        "Asked for pricing" in json.dumps(r[0])
        for r in db_session.execute(text("SELECT metadata FROM tenant_audit_events"))
    )  # note text never lands in the audit log


@pytest.mark.db
def test_contact_search_and_lead_correction(dial: dict[str, Any]) -> None:
    t, a = dial["t"], dial["agent"]
    person = lead(dial["owner"], t, CUSTOMER, consent=True)
    lead(dial["owner"], t, "+14155550131", consent=False)
    assert a.get(d(t, "/contacts?q=A")).json() == []  # too short
    hits = a.get(d(t, "/contacts?q=asha")).json()
    assert {h["phone"] for h in hits} == {CUSTOMER, "+14155550131"}
    ctx = a.get(d(t, f"/contacts/{person['id']}")).json()
    assert ctx["eligibility"] == "eligible" and ctx["recent_calls"] == []

    set_bridge(a, t)
    call = place(a, dial, to="+14155550133").json()["call"]
    mismatch = a.patch(
        d(t, f"/calls/{call['id']}/lead"), json={"lead_id": person["id"]}, headers=csrf(a)
    )
    assert mismatch.json()["error"]["code"] == "lead_phone_mismatch"
    linked = place(a, dial, lead_id=person["id"]).json()["call"]
    unlinked = a.patch(d(t, f"/calls/{linked['id']}/lead"), json={"lead_id": None}, headers=csrf(a))
    assert unlinked.json()["call"]["lead_id"] is None


# ------------------------------------------------------------------ favorites


@pytest.mark.db
def test_favorites_are_private_per_user(dial: dict[str, Any]) -> None:
    t, a, a2 = dial["t"], dial["agent"], dial["agent2"]
    fav = a.post(
        d(t, "/favorites"),
        json={"display_name": "Office", "destination": "+1 415 555 0123"},
        headers=csrf(a),
    )
    assert fav.status_code == 201 and fav.json()["destination"] == CUSTOMER
    dup = a.post(
        d(t, "/favorites"), json={"display_name": "Again", "destination": CUSTOMER}, headers=csrf(a)
    )
    assert dup.json()["error"]["code"] == "favorite_exists"
    assert (
        a.post(
            d(t, "/favorites"), json={"display_name": "Bad", "destination": "1"}, headers=csrf(a)
        ).status_code
        == 400
    )
    person = lead(dial["owner"], t, "+14155550140", consent=False)
    by_lead = a.post(d(t, "/favorites"), json={"lead_id": person["id"]}, headers=csrf(a)).json()
    assert by_lead["display_name"] == "Asha Rao" and by_lead["lead_name"] == "Asha Rao"
    assert [f["display_name"] for f in a.get(d(t, "/favorites")).json()] == ["Office", "Asha Rao"]
    fid = fav.json()["id"]
    assert a2.get(d(t, "/favorites")).json() == []
    assert a2.delete(d(t, f"/favorites/{fid}"), headers=csrf(a2)).status_code == 404
    renamed = a.patch(d(t, f"/favorites/{fid}"), json={"display_name": "HQ"}, headers=csrf(a))
    assert renamed.json()["display_name"] == "HQ"
    assert a.delete(d(t, f"/favorites/{fid}"), headers=csrf(a)).status_code == 204


# ------------------------------------------------------------------ permissions & isolation


@pytest.mark.db
def test_permissions_visibility_and_tenant_isolation(dial: dict[str, Any]) -> None:
    t, a, a2, m, v = dial["t"], dial["agent"], dial["agent2"], dial["manager"], dial["viewer"]
    assert v.get(d(t, "/config")).status_code == 403
    assert place(v, dial, to=CUSTOMER).status_code == 403
    set_bridge(a, t)
    set_bridge(a2, t, "+14155550198")
    mine = place(a, dial, to=CUSTOMER).json()["call"]
    theirs = place(a2, dial, to="+14155550124").json()["call"]

    # Agents see only their own calls; managers (telephony.calls.view) see all.
    assert [c["id"] for c in a.get(d(t, "/calls")).json()["items"]] == [mine["id"]]
    assert a.get(d(t, "/calls?owner=all")).json()["total"] == 1
    assert m.get(d(t, "/calls")).json()["total"] == 2
    assert a.get(d(t, f"/calls/{theirs['id']}")).status_code == 404
    assert a.post(d(t, f"/calls/{theirs['id']}/hangup"), headers=csrf(a)).status_code == 404
    assert a.post(u(t, f"/calls/{theirs['id']}/hangup"), headers=csrf(a)).status_code == 404
    assert (
        a.post(
            d(t, f"/calls/{theirs['id']}/notes"), json={"body": "x"}, headers=csrf(a)
        ).status_code
        == 404
    )
    # Filters.
    assert m.get(d(t, "/calls?q=0124")).json()["total"] == 1
    assert m.get(d(t, "/calls?status=active")).json()["total"] == 2
    assert m.get(d(t, "/calls?status=nope")).status_code == 400

    # Another workspace sees nothing of this one.
    outsider = dial["owner"]
    other_t = workspace_id(outsider, "Other Co", "other-co")
    assert outsider.get(d(other_t, f"/calls/{mine['id']}")).status_code == 404
    assert outsider.get(d(other_t, "/calls")).json()["total"] == 0
    assert outsider.get(d(other_t, "/config")).json()["providers"] == []


@pytest.mark.db
def test_recent_calls_filters_pagination_and_timeline_reference(
    dial: dict[str, Any], db_session: Session
) -> None:
    """Spec §13/§15: server-side filters + pagination, note/outcome indicators, and CRM
    timeline entries that reference the call record instead of copying it."""
    t, a, m = dial["t"], dial["agent"], dial["manager"]
    set_bridge(a, t)
    person = lead(dial["owner"], t, CUSTOMER, consent=True)
    first = place(a, dial, lead_id=person["id"]).json()["call"]
    hook(dial, status(first["provider_call_id"], "busy", 1))
    others = [place(a, dial, to=f"+1415555013{i}").json()["call"] for i in range(3)]
    a.post(d(t, f"/calls/{first['id']}/notes"), json={"body": "Left a voicemail"}, headers=csrf(a))
    a.put(d(t, f"/calls/{first['id']}/disposition"), json={"code": "busy"}, headers=csrf(a))

    page1 = m.get(d(t, "/calls?page_size=2")).json()
    page2 = m.get(d(t, "/calls?page_size=2&page=2")).json()
    assert page1["total"] == page2["total"] == 4
    ids = [c["id"] for c in page1["items"] + page2["items"]]
    assert len(set(ids)) == 4 and ids[0] == others[-1]["id"]  # newest first, no overlap
    assert m.get(d(t, "/calls?page_size=101")).status_code == 422

    by_lead = m.get(d(t, f"/calls?lead_id={person['id']}")).json()
    assert [c["id"] for c in by_lead["items"]] == [first["id"]]
    row = by_lead["items"][0]
    assert row["lead_name"] == "Asha Rao" and row["note_count"] == 1
    assert row["disposition"] == "busy" and row["owner_name"]
    assert m.get(d(t, "/calls?direction=inbound")).json()["total"] == 0
    assert m.get(d(t, f"/calls?provider_id={dial['p']['id']}")).json()["total"] == 4
    assert m.get(d(t, f"/calls?provider_id={uuid.uuid4()}")).json()["total"] == 0
    ended = a.get(d(t, f"/calls/{first['id']}")).json()["call"]["status"]
    assert [c["id"] for c in m.get(d(t, f"/calls?status={ended}")).json()["items"]] == [first["id"]]
    assert m.get(d(t, "/calls?status=active")).json()["total"] == 3
    assert m.get(d(t, "/calls?q=Asha")).json()["total"] == 1
    today = datetime.now(UTC).date()
    assert m.get(d(t, f"/calls?date_from={today}&date_to={today}")).json()["total"] == 4
    tomorrow = today + timedelta(days=1)
    assert m.get(d(t, f"/calls?date_from={tomorrow}")).json()["total"] == 0
    assert m.get(d(t, "/calls?owner=not-a-uuid")).status_code == 400

    # Every call event on the lead's timeline points at this call; no call data is copied.
    rows = db_session.execute(
        text("SELECT event_type, metadata FROM lead_activity_events WHERE lead_id = :l"),
        {"l": person["id"]},
    ).all()
    calls = [(e, det) for e, det in rows if e.startswith("call.")]
    assert {e for e, _ in calls} >= {
        "call.placed",
        "call.ended",
        "call.note_added",
        "call.outcome_set",
    }
    assert all(det["call_id"] == first["id"] for _, det in calls)
    assert all(CUSTOMER not in json.dumps(det) for _, det in calls)
    assert all("Left a voicemail" not in json.dumps(det) for _, det in calls)
