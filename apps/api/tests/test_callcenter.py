# ruff: noqa: E501
"""Phase 15 — Human Call Center. Twilio is emulated (DialerTwilio + "modify call" and
number configuration); inbound calls arrive on the signed inbound webhook; the worker
tick is run directly. No real network, account or phone.

Covers: business hours / priority ageing (unit), queue setup configures the number's
inbound webhook, signature check, idempotent provider retries, offers by strategy,
decline → next agent, atomic accept → live call redirected to the agent's phone, busy
agents cannot dial out, wrap-up rules (call must be over, required note, opt-out → DNC,
Phase 7 outcome), follow-ups with assignee, presence lease expiry and version conflict,
closed / full / overflow / max-wait, blind transfer to a queue, unsupported features
reported (not simulated), permissions and tenant isolation, event-feed audiences."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, unquote, urlencode
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.models_callcenter import CallCenterQueue, CallCenterQueueEntry
from app.services.callcenter import routing
from tests.auth_helpers import csrf, workspace_id
from tests.test_dialer import SID, DialerTwilio, set_bridge, sign, status
from tests.test_dialer import dial as _dial_fixture
from tests.test_telephony import FROM, PUBLIC_BASE

dial = _dial_fixture
CALLER = "+14155550123"
AGENT2_PHONE = "+14155550188"


class CCTwilio(DialerTwilio):
    """+ modify-call (inline TwiML), incoming-number configuration, conferences
    (participants: add / update / remove), recordings (audio, delete)."""

    def __init__(self) -> None:
        super().__init__()
        self.twiml: dict[str, list[str]] = {}
        self.inbound_config: dict[str, dict[str, str]] = {}
        self.fail_redirect = False
        self.fail_participant = False
        self.participants: dict[str, dict[str, str]] = {}
        self.updates: list[tuple[str, str, dict[str, str]]] = []
        self.removed: list[str] = []
        self.deleted_recordings: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.split(f"/Accounts/{SID}", 1)[-1]
        form = (
            {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            if request.content
            else {}
        )
        if (
            path.startswith("/Conferences/")
            and path.endswith("/Participants.json")
            and request.method == "POST"
        ):
            if self.fail_participant:
                return httpx.Response(
                    400, json={"code": 21217, "status": 400, "message": "Phone number is not valid"}
                )
            name = unquote(path.split("/")[2])
            psid = "CA" + uuid.uuid4().hex
            self.participants[psid] = {**form, "conference": name}
            self.calls[psid] = {"sid": psid, "status": "queued", "to": form["To"], "from": form["From"], "date_created": None,
                                "start_time": None, "end_time": None, "duration": None}  # fmt: skip
            return httpx.Response(201, json={"call_sid": psid, "label": form.get("Label")})
        if path.startswith("/Conferences/") and "/Participants/" in path:
            csid, psid = path.split("/")[2], path.split("/")[4].removesuffix(".json")
            if request.method == "DELETE":
                self.removed.append(psid)
                return httpx.Response(204)
            self.updates.append((csid, psid, form))
            return httpx.Response(200, json={"call_sid": psid})
        if path == "/Conferences.json":
            return httpx.Response(200, json={"conferences": []})
        if path.startswith("/Recordings/") and path.endswith(".mp3"):
            return httpx.Response(
                200, content=b"ID3-fake-audio", headers={"Content-Type": "audio/mpeg"}
            )
        if path.startswith("/Recordings/") and request.method == "DELETE":
            self.deleted_recordings.append(path.split("/")[2].removesuffix(".json"))
            return httpx.Response(204)
        if request.method == "POST" and path.startswith("/IncomingPhoneNumbers/"):
            sid = path.split("/")[2].removesuffix(".json")
            self.inbound_config[sid] = {
                k: v[0] for k, v in parse_qs(request.content.decode()).items()
            }
            return httpx.Response(200, json={"sid": sid})
        if request.method == "POST" and path.startswith("/Calls/"):
            form = parse_qs(request.content.decode())
            if "Twiml" in form:
                sid = path.split("/")[2].removesuffix(".json")
                if self.fail_redirect or sid not in self.calls:
                    return httpx.Response(
                        404, json={"code": 20404, "status": 404, "message": "Call not in progress"}
                    )
                self.twiml.setdefault(sid, []).append(form["Twiml"][0])
                return httpx.Response(200, json=self.calls[sid])
        return super().handler(request)

    def ring(self, sid: str) -> None:
        self.calls[sid] = {"sid": sid, "status": "in-progress", "to": FROM, "from": CALLER, "date_created": None,
                           "start_time": None, "end_time": None, "duration": None}  # fmt: skip


@pytest.fixture
def cc(dial: dict[str, Any]) -> dict[str, Any]:
    from app.services.telephony import registry

    fake = CCTwilio()
    registry._TEST_TRANSPORT["twilio"] = httpx.MockTransport(fake.handler)
    dial["fake"] = fake
    return dial


def c(t: str, path: str) -> str:
    return f"/api/v1/tenants/{t}/call-center{path}"


def tick(n: int = 1) -> None:
    from app.db.session import _session_factory
    from app.services.callcenter import service

    for _ in range(n):
        service.run_once(_session_factory())


def inbound(
    cc: dict[str, Any], sid: str, *, token_ok: bool = True, caller: str = CALLER
) -> httpx.Response:
    path = f"/api/v1/webhooks/telephony/twilio/{cc['p']['id']}/inbound"
    params = {
        "CallSid": sid,
        "AccountSid": SID,
        "From": caller,
        "To": FROM,
        "CallStatus": "ringing",
        "Direction": "inbound",
    }
    sig = sign(f"{PUBLIC_BASE}{path}", params) if token_ok else "bad"
    return cc["hook"].post(
        path,
        content=urlencode(params),
        headers={"Content-Type": "application/x-www-form-urlencoded", "X-Twilio-Signature": sig},
    )


def status_hook(cc: dict[str, Any], sid: str, st: str, seq: int) -> httpx.Response:
    path = f"/api/v1/webhooks/telephony/twilio/{cc['p']['id']}"
    params = status(sid, st, seq)
    return cc["hook"].post(path, content=urlencode(params), headers={"Content-Type": "application/x-www-form-urlencoded",
                                                                     "X-Twilio-Signature": sign(f"{PUBLIC_BASE}{path}", params)})  # fmt: skip


def room_hook(cc: dict[str, Any], kind: str, **params: str) -> httpx.Response:
    path = f"/api/v1/webhooks/telephony/twilio/{cc['p']['id']}/{kind}"
    params = {"AccountSid": SID, **params}
    return cc["hook"].post(path, content=urlencode(params), headers={"Content-Type": "application/x-www-form-urlencoded",
                                                                     "X-Twilio-Signature": sign(f"{PUBLIC_BASE}{path}", params)})  # fmt: skip


def joined(cc: dict[str, Any], *sids: str, conf_sid: str = "CF" + "1" * 32) -> str:
    """Emulate Twilio conference callbacks: the room starts and these calls join it."""
    fake = cc["fake"]
    name = next(v["conference"] for v in fake.participants.values())
    assert (
        room_hook(
            cc,
            "conference",
            StatusCallbackEvent="conference-start",
            FriendlyName=name,
            ConferenceSid=conf_sid,
        ).status_code
        == 204
    )
    for sid in sids:
        res = room_hook(
            cc,
            "conference",
            StatusCallbackEvent="participant-join",
            FriendlyName=name,
            ConferenceSid=conf_sid,
            CallSid=sid,
        )
        assert res.status_code == 204
    return name


def psid_to(fake: CCTwilio, to: str) -> str:
    return next(k for k, v in fake.participants.items() if v["To"] == to)


def user_id(cli: Any) -> str:
    return str(cli.get("/api/v1/auth/me").json()["user"]["id"])


def go_available(cli: Any, t: str) -> dict[str, Any]:
    sess = "sess-" + uuid.uuid4().hex[:12]
    assert (
        cli.post(
            c(t, "/presence/heartbeat"), json={"session_id": sess}, headers=csrf(cli)
        ).status_code
        == 200
    )
    res = cli.put(
        c(t, "/presence"), json={"session_id": sess, "status": "available"}, headers=csrf(cli)
    )
    assert res.status_code == 200, res.text
    return {"session": sess, **res.json()}


def setup_center(cc: dict[str, Any], **queue: Any) -> dict[str, Any]:
    t, o = cc["t"], cc["owner"]
    team = o.post(c(t, "/teams"), json={"name": "Sales desk"}, headers=csrf(o)).json()
    for name in ("agent", "agent2"):
        res = o.put(
            c(t, f"/teams/{team['id']}/members"),
            json={"user_id": user_id(cc[name]), "skills": ["Hindi", "sales"]},
            headers=csrf(o),
        )
        assert res.status_code == 200, res.text
    body = {"team_id": team["id"], "name": "Sales", "strategy": "longest_idle", "skills": ["hindi"], "greeting": "Thanks for calling.",
            "closed_message": "We are closed.", "script": "Greet, confirm the name, ask how we can help.",
            "number_ids": [cc["num"]], "max_wait_s": 120, **queue}  # fmt: skip
    res = o.post(c(t, "/queues"), json=body, headers=csrf(o))
    assert res.status_code == 201, res.text
    return {"team": team, "queue": res.json()["queue"], "problems": res.json()["number_problems"]}


# ------------------------------------------------------------------ unit


def test_business_hours_and_priority_ageing() -> None:
    q = CallCenterQueue(business_hours=routing.validate_hours({"timezone": "Asia/Kolkata", "days": ["mon", "tue"], "start": "09:00", "end": "18:00"}),
                        priority=5)  # fmt: skip
    mon_10_ist = datetime(2026, 11, 30, 4, 30, tzinfo=UTC)
    assert routing.is_open(q, mon_10_ist)
    assert not routing.is_open(q, mon_10_ist + timedelta(hours=9))  # 19:00 IST
    assert not routing.is_open(q, mon_10_ist + timedelta(days=2))  # Wednesday
    assert routing.is_open(CallCenterQueue(business_hours={}), mon_10_ist)  # no hours = always open
    for bad in ({"timezone": "Mars/Base", "days": ["mon"], "start": "09:00", "end": "10:00"},
                {"timezone": "UTC", "days": ["mon"], "start": "18:00", "end": "09:00"}, {"timezone": "UTC", "days": [], "start": "09:00", "end": "10:00"}):  # fmt: skip
        with pytest.raises(Exception, match=r"time zone|Business hours"):
            routing.validate_hours(bad)
    # A low-priority caller who has waited long enough overtakes a fresh high-priority one.
    hi, lo = CallCenterQueue(priority=1), CallCenterQueue(priority=9)
    fresh = CallCenterQueueEntry(priority=1, entered_at=mon_10_ist)
    old = CallCenterQueueEntry(priority=9, entered_at=mon_10_ist - timedelta(minutes=10))
    assert routing._effective_priority(lo, old, mon_10_ist) < routing._effective_priority(
        hi, fresh, mon_10_ist
    )


# ------------------------------------------------------------------ inbound → offer → accept → wrap-up


@pytest.mark.db
def test_inbound_offer_decline_accept_wrapup(cc: dict[str, Any], db_session: Session) -> None:
    t, o, a1, a2, fake = cc["t"], cc["owner"], cc["agent"], cc["agent2"], cc["fake"]
    lead = o.post(
        f"/api/v1/tenants/{t}/crm/leads",
        json={"first_name": "Ravi", "phone": CALLER},
        headers=csrf(o),
    ).json()
    setup = setup_center(cc)
    assert setup["problems"] == []
    cfg = fake.inbound_config[
        "PN" + "1" * 32
    ]  # the queue's number now rings our signed inbound webhook
    assert (
        cfg["VoiceUrl"] == f"{PUBLIC_BASE}/api/v1/webhooks/telephony/twilio/{cc['p']['id']}/inbound"
    )
    assert (
        set_bridge(a1, t).status_code == 200 and set_bridge(a2, t, AGENT2_PHONE).status_code == 200
    )
    go_available(a1, t)
    go_available(a2, t)

    assert inbound(cc, "CA" + "9" * 32, token_ok=False).status_code == 403
    sid = "CA" + "7" * 32
    fake.ring(sid)
    res = inbound(cc, sid)
    assert (
        res.status_code == 200
        and "Thanks for calling." in res.text
        and '<Play loop="0">' in res.text
    )
    assert "Thanks for calling." in inbound(cc, sid).text  # provider retry: same answer
    rows = db_session.execute(text("SELECT e.status, c.channel, c.contact_id::text FROM callcenter_queue_entries e JOIN telephony_calls c ON c.id = e.call_id "
                                   "WHERE c.provider_call_id = :s"), {"s": sid}).all()  # fmt: skip
    assert rows == [("waiting", "inbound", lead["id"])]  # one entry, caller matched to the CRM lead

    tick()
    w1, w2 = a1.get(c(t, "/workspace")).json(), a2.get(c(t, "/workspace")).json()
    assert (
        len(w1["offers"]) == 1 and w2["offers"] == []
    )  # longest idle first (agent went available first)
    offer = w1["offers"][0]
    assert offer["queue"] == "Sales" and offer["caller"]["lead"]["name"] == "Ravi"
    assert a2.post(c(t, f"/offers/{offer['entry_id']}/accept"), headers=csrf(a2)).status_code == 404
    assert (
        a1.post(c(t, f"/offers/{offer['entry_id']}/decline"), headers=csrf(a1)).status_code == 204
    )
    tick()
    assert a1.get(c(t, "/workspace")).json()["offers"] == []  # who declined is not offered again
    offer = a2.get(c(t, "/workspace")).json()["offers"][0]

    res = a2.post(c(t, f"/offers/{offer['entry_id']}/accept"), headers=csrf(a2))
    assert res.status_code == 200, res.text
    assert "<Conference" in fake.twiml[sid][-1]  # the caller moves into a call room...
    agent_leg = psid_to(fake, AGENT2_PHONE)  # ...and agent2's phone is dialled into it
    assert fake.participants[agent_leg]["EndConferenceOnExit"] == "true"
    joined(cc, sid, agent_leg)
    assert (
        a2.post(c(t, f"/offers/{offer['entry_id']}/accept"), headers=csrf(a2)).status_code == 409
    )  # not twice
    w2 = a2.get(c(t, "/workspace")).json()
    assert w2["presence"]["status"] == "on_call" and w2["current"]["script"].startswith("Greet")
    caps = w2["current"]["capabilities"]
    assert (
        caps["transfer_blind"]["supported"]
        and caps["hold"]["supported"]
        and caps["consult"]["supported"]
    )
    assert not caps["monitor"]["supported"] and "Monitoring is off" in caps["monitor"]["reason"]
    room = w2["current"]["room"]
    assert {(x["role"], x["status"]) for x in room["participants"]} == {
        ("customer", "joined"),
        ("agent", "joined"),
    }
    sup = o.get(c(t, "/supervisor")).json()
    assert [x["status"] for x in sup["agents"] if x["user_id"] == user_id(a2)] == ["on_call"]
    assert len(sup["active_calls"]) == 1 and sup["waiting"] == []
    busy = a2.post(c(t, "/calls"), json={"channel": "phone_bridge", "provider_id": cc["p"]["id"], "from_number_id": cc["num"], "to": "+14155550124",
                                         "idempotency_key": uuid.uuid4().hex}, headers=csrf(a2))  # fmt: skip
    assert busy.status_code == 409 and busy.json()["error"]["code"] == "callcenter_busy"

    codes = {x["code"]: x["id"] for x in a2.get(c(t, "/dispositions")).json()["items"]}
    early = a2.post(
        c(t, f"/calls/{w2['current']['call_id']}/wrap-up"),
        json={"disposition_code_id": codes["opt_out"]},
        headers=csrf(a2),
    )
    assert early.json()["error"]["code"] == "callcenter_call_active"
    assert status_hook(cc, sid, "completed", 5).status_code == 204
    tick()
    w2 = a2.get(c(t, "/workspace")).json()
    assert w2["presence"]["status"] == "wrap_up" and w2["current"]["wrapped_up"] is False
    call_id = w2["current"]["call_id"]
    need_note = a2.post(
        c(t, f"/calls/{call_id}/wrap-up"),
        json={"disposition_code_id": codes["escalated"]},
        headers=csrf(a2),
    )
    assert need_note.json()["error"]["code"] == "callcenter_note_required"
    when = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    other = a2.post(c(t, f"/calls/{call_id}/wrap-up"), json={"disposition_code_id": codes["opt_out"], "follow_up_at": when, "follow_up_assignee": user_id(a1)},
                    headers=csrf(a2))  # fmt: skip
    assert other.status_code == 403  # only a supervisor assigns follow-ups to someone else
    res = a2.post(c(t, f"/calls/{call_id}/wrap-up"), json={"disposition_code_id": codes["opt_out"], "notes": "Asked to stop calls.",
                                                        "follow_up_at": when, "follow_up_timezone": "Asia/Kolkata"}, headers=csrf(a2))  # fmt: skip
    assert res.status_code == 200, res.text
    assert (
        db_session.execute(
            text("SELECT do_not_contact FROM leads WHERE id = :i"), {"i": lead["id"]}
        ).scalar()
        is True
    )
    assert (
        db_session.execute(
            text("SELECT code FROM call_dispositions WHERE call_id = :i"), {"i": call_id}
        ).scalar()
        == "not_interested"
    )
    assert a2.get(c(t, "/workspace")).json()["presence"]["status"] == "available"
    fus = a2.get(c(t, "/follow-ups")).json()["items"]
    assert len(fus) == 1 and fus[0]["lead_name"] == "Ravi"
    hist = o.get(c(t, "/history")).json()["items"]
    assert (
        hist[0]["disposition"] == "Do not call me again"
        and hist[0]["queue"] == "Sales"
        and hist[0]["queue_outcome"] == "assigned"
    )
    assert a1.get(c(t, "/history")).json()["items"] == []  # agents see their own calls only

    # Event feed: own + "all" audiences only.
    ev2 = [e["type"] for e in a2.get(c(t, "/events")).json()["events"]]
    ev1 = a1.get(c(t, "/events")).json()["events"]
    assert "queue.call.offered" in ev2 and "call.wrapup.required" in ev2
    assert all(e["type"] != "call.wrapup.required" for e in ev1)
    cur = a2.get(c(t, "/events")).json()["cursor"]
    assert a2.get(c(t, f"/events?cursor={cur}")).json()["events"] == []


@pytest.mark.db
def test_accept_rolls_back_when_the_provider_fails(cc: dict[str, Any], db_session: Session) -> None:
    t, a1, fake = cc["t"], cc["agent"], cc["fake"]
    setup_center(cc)
    set_bridge(a1, t)
    go_available(a1, t)
    sid = "CA" + "6" * 32
    fake.ring(sid)
    inbound(cc, sid)
    tick()
    offer = a1.get(c(t, "/workspace")).json()["offers"][0]
    fake.fail_redirect = True
    res = a1.post(c(t, f"/offers/{offer['entry_id']}/accept"), headers=csrf(a1))
    assert res.json()["error"]["code"] == "callcenter_connect_failed"
    assert (
        db_session.execute(
            text("SELECT status FROM callcenter_queue_entries WHERE id = :i"),
            {"i": offer["entry_id"]},
        ).scalar()
        == "waiting"
    )
    assert (
        a1.get(c(t, "/workspace")).json()["presence"]["status"] == "available"
    )  # never shown as on a call


# ------------------------------------------------------------------ closed / full / overflow / max wait


@pytest.mark.db
def test_closed_full_overflow_and_max_wait(cc: dict[str, Any], db_session: Session) -> None:
    t, o, fake = cc["t"], cc["owner"], cc["fake"]
    today = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")[
        datetime.now(ZoneInfo("UTC")).weekday()
    ]
    others = [d for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun") if d != today]
    s = setup_center(
        cc, business_hours={"timezone": "UTC", "days": others, "start": "00:00", "end": "23:59"}
    )
    res = inbound(cc, "CA" + "5" * 32)
    assert "We are closed." in res.text and "<Hangup/>" in res.text
    assert db_session.execute(text("SELECT count(*) FROM callcenter_queue_entries")).scalar() == 0

    q = s["queue"]
    body = {
        k: q[k]
        for k in (
            "team_id",
            "name",
            "strategy",
            "skills",
            "greeting",
            "closed_message",
            "script",
            "number_ids",
            "max_wait_s",
        )
    }
    overflow = o.post(
        c(t, "/queues"),
        json={**body, "name": "Overflow", "number_ids": [], "skills": []},
        headers=csrf(o),
    ).json()["queue"]
    res = o.put(
        c(t, f"/queues/{q['id']}"),
        json={**body, "overflow_queue_id": overflow["id"]},
        headers=csrf(o),
    )
    assert res.status_code == 200, res.text
    assert (
        o.put(
            c(t, f"/queues/{q['id']}"), json={**body, "overflow_queue_id": q["id"]}, headers=csrf(o)
        ).status_code
        == 400
    )

    sid = "CA" + "4" * 32
    fake.ring(sid)
    assert "Thanks for calling." in inbound(cc, sid).text
    db_session.execute(
        text("UPDATE callcenter_queue_entries SET entered_at = now() - interval '10 minutes'")
    )
    db_session.commit()
    tick()  # nobody available + waited past max_wait → overflow queue
    rows = db_session.execute(
        text(
            "SELECT q.name, e.status FROM callcenter_queue_entries e JOIN callcenter_queues q ON q.id = e.queue_id ORDER BY e.created_at"
        )
    ).all()
    assert rows == [("Sales", "overflowed"), ("Overflow", "waiting")]
    tick()  # the overflow queue's max wait also passed (entered_at is kept) → caller told and released
    assert (
        db_session.execute(
            text("SELECT status FROM callcenter_queue_entries WHERE queue_id = :q"),
            {"q": overflow["id"]},
        ).scalar()
        == "expired"
    )
    assert "We are closed." in fake.twiml[sid][-1]

    # Paused, no overflow capacity → busy message, no entry.
    assert (
        o.put(c(t, f"/queues/{q['id']}/paused"), json={"paused": True}, headers=csrf(o)).json()[
            "paused"
        ]
        is True
    )
    assert (
        o.put(
            c(t, f"/queues/{overflow['id']}/paused"), json={"paused": True}, headers=csrf(o)
        ).status_code
        == 200
    )
    assert "All our agents are busy" in inbound(cc, "CA" + "3" * 32).text


# ------------------------------------------------------------------ transfer + presence


@pytest.mark.db
def test_blind_transfer_to_queue_and_presence_rules(
    cc: dict[str, Any], db_session: Session
) -> None:
    t, o, a1, fake = cc["t"], cc["owner"], cc["agent"], cc["fake"]
    s = setup_center(cc)
    q = s["queue"]
    body = {
        k: q[k]
        for k in (
            "team_id",
            "name",
            "strategy",
            "skills",
            "greeting",
            "closed_message",
            "script",
            "max_wait_s",
        )
    }
    support = o.post(
        c(t, "/queues"),
        json={**body, "name": "Support", "greeting": "Support line, please hold."},
        headers=csrf(o),
    ).json()["queue"]
    set_bridge(a1, t)
    me = go_available(a1, t)
    stale = a1.put(
        c(t, "/presence"),
        json={"session_id": me["session"], "status": "break", "version": me["version"] - 1},
        headers=csrf(a1),
    )
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "presence_conflict"
    sid = "CA" + "2" * 32
    fake.ring(sid)
    inbound(cc, sid)
    tick()
    entry = a1.get(c(t, "/workspace")).json()["offers"][0]["entry_id"]
    a1.post(c(t, f"/offers/{entry}/accept"), headers=csrf(a1))
    call_id = a1.get(c(t, "/workspace")).json()["current"]["call_id"]
    assert (
        a1.put(
            c(t, "/presence"),
            json={"session_id": me["session"], "status": "break"},
            headers=csrf(a1),
        ).json()["error"]["code"]
        == "presence_on_call"
    )
    bad = a1.post(
        c(t, f"/calls/{call_id}/transfer"),
        json={"target_type": "number", "target_ref": "nope"},
        headers=csrf(a1),
    )
    assert bad.status_code == 422 and bad.json()["error"]["details"]["field"] == "phone"
    res = a1.post(
        c(t, f"/calls/{call_id}/transfer"),
        json={"target_type": "queue", "target_ref": support["id"]},
        headers=csrf(a1),
    )
    assert res.status_code == 200 and res.json()["status"] == "completed", res.text
    assert "Support line, please hold." in fake.twiml[sid][-1]
    assert a1.get(c(t, "/workspace")).json()["presence"]["status"] == "wrap_up"
    rows = db_session.execute(
        text(
            "SELECT q.name, e.status, e.transfers FROM callcenter_queue_entries e JOIN callcenter_queues q ON q.id = e.queue_id ORDER BY e.created_at"
        )
    ).all()
    assert rows == [("Sales", "cancelled", 1), ("Support", "waiting", 1)]

    # Lease: an agent whose browser stopped sending heartbeats is shown offline.
    db_session.execute(
        text(
            "UPDATE agent_presence SET status = 'available', wrap_up_until = NULL, lease_expires_at = now() - interval '1 minute'"
        )
    )
    db_session.commit()
    tick()
    assert a1.get(c(t, "/workspace")).json()["presence"]["status"] == "offline"
    assert (
        db_session.execute(
            text("SELECT reason FROM agent_presence_history ORDER BY created_at DESC LIMIT 1")
        ).scalar()
        == "Connection lost (no heartbeat)"
    )


# ------------------------------------------------------------------ permissions + isolation


@pytest.mark.db
def test_permissions_settings_and_isolation(cc: dict[str, Any]) -> None:
    t, o, a1, viewer = cc["t"], cc["owner"], cc["agent"], cc["viewer"]
    s = setup_center(cc)
    assert viewer.get(c(t, "/workspace")).status_code == 403
    assert a1.post(c(t, "/teams"), json={"name": "x"}, headers=csrf(a1)).status_code == 403
    assert (
        a1.put(
            c(t, f"/queues/{s['queue']['id']}/paused"), json={"paused": True}, headers=csrf(a1)
        ).status_code
        == 403
    )
    assert a1.get(c(t, "/supervisor")).status_code == 403
    uid = user_id(a1)
    assert (
        a1.put(
            c(t, f"/agents/{uid}/presence"),
            json={"status": "break", "reason": "lunch"},
            headers=csrf(a1),
        ).status_code
        == 403
    )
    assert (
        o.put(
            c(t, f"/agents/{uid}/presence"), json={"status": "break", "reason": ""}, headers=csrf(o)
        ).status_code
        == 422
    )
    res = o.put(
        c(t, f"/agents/{uid}/presence"),
        json={"status": "break", "reason": "Team meeting"},
        headers=csrf(o),
    )
    assert res.status_code == 200 and res.json()["reason"] == "Supervisor: Team meeting"
    st = o.get(c(t, "/settings")).json()
    assert st["recording_policy"] == "off"
    rec = o.put(
        c(t, "/settings"),
        json={"version": st["version"], "recording_policy": "all"},
        headers=csrf(o),
    )
    assert (
        rec.json()["error"]["code"] == "callcenter_disclosure_required"
    )  # callers must be told first
    ok = o.put(c(t, "/settings"), json={"version": st["version"], "wrap_up_s": 30}, headers=csrf(o))
    assert ok.json()["wrap_up_s"] == 30
    assert (
        o.put(
            c(t, "/settings"), json={"version": st["version"], "wrap_up_s": 45}, headers=csrf(o)
        ).status_code
        == 409
    )
    caps = a1.get(c(t, "/capabilities")).json()["items"]
    assert all(caps[k]["supported"] for k in ("hold", "consult", "conference", "transfer_warm"))
    # Off until an admin enables them with a caller disclosure; the reason says so.
    assert {k for k, v in caps.items() if not v["supported"]} == {
        "monitor",
        "whisper",
        "barge",
        "recording",
    }
    # Another workspace sees nothing of this one.
    t2 = workspace_id(o, "Other Co", "other-co")
    assert o.get(c(t2, "/queues")).json()["items"] == []
    assert (
        o.put(
            c(t2, f"/queues/{s['queue']['id']}/paused"), json={"paused": True}, headers=csrf(o)
        ).status_code
        == 404
    )


def test_softphone_token_incoming_grant_only_when_asked() -> None:
    import base64
    import json

    from app.services.telephony.adapters.twilio import access_token

    def grant(tok: str) -> dict[str, Any]:
        body = tok.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))["grants"][
            "voice"
        ]

    kw = {
        "account_sid": SID,
        "api_key_sid": "SK" + "0" * 32,
        "api_key_secret": "s" * 32,
        "app_sid": "AP" + "0" * 32,
        "identity": "u1",
    }
    assert grant(access_token(**kw))["incoming"] == {
        "allow": False
    }  # Phase 7 dialer: outgoing only
    assert grant(access_token(**kw, incoming=True))["incoming"] == {
        "allow": True
    }  # call-center agents


# ------------------------------------------------------------------ conference room controls


OWNER_PHONE = "+14155550166"
CF = "CF" + "1" * 32


def _connected(cc: dict[str, Any], sid: str, agent: Any, phone: str) -> tuple[str, str, str]:
    """Inbound call accepted by `agent` and both legs joined. Returns (call_id, agent_leg, room)."""
    t, fake = cc["t"], cc["fake"]
    fake.ring(sid)
    assert "Thanks for calling." in inbound(cc, sid).text
    tick()
    entry = agent.get(c(t, "/workspace")).json()["offers"][0]["entry_id"]
    assert agent.post(c(t, f"/offers/{entry}/accept"), headers=csrf(agent)).status_code == 200
    leg = psid_to(fake, phone)
    name = joined(cc, sid, leg)
    return agent.get(c(t, "/workspace")).json()["current"]["call_id"], leg, name


@pytest.mark.db
def test_hold_mute_consult_three_way_and_complete(cc: dict[str, Any]) -> None:
    t, a1, a2, fake = cc["t"], cc["agent"], cc["agent2"], cc["fake"]
    setup_center(cc)
    set_bridge(a1, t)
    set_bridge(a2, t, AGENT2_PHONE)
    go_available(a1, t)
    sid = "CA" + "8" * 32
    call_id, leg1, name = _connected(cc, sid, a1, "+14155550199")

    res = a1.post(c(t, f"/calls/{call_id}/hold"), json={"on": True}, headers=csrf(a1))
    assert res.status_code == 200 and res.json() == {"held": True}
    assert fake.updates[-1] == (
        CF,
        sid,
        {"Hold": "true", "HoldUrl": fake.updates[-1][2]["HoldUrl"], "HoldMethod": "GET"},
    )
    n = len(fake.updates)
    assert a1.post(c(t, f"/calls/{call_id}/hold"), json={"on": True}, headers=csrf(a1)).json() == {
        "held": True
    }
    assert len(fake.updates) == n  # idempotent: nothing sent twice
    assert a1.get(c(t, "/workspace")).json()["current"]["room"]["customer_held"] is True
    a1.post(c(t, f"/calls/{call_id}/hold"), json={"on": False}, headers=csrf(a1))
    assert fake.updates[-1][1:] == (sid, {"Hold": "false"})
    assert a1.post(c(t, f"/calls/{call_id}/mute"), json={"on": True}, headers=csrf(a1)).json() == {
        "muted": True
    }
    assert fake.updates[-1][1:] == (
        leg1,
        {"Muted": "true"},
    )  # works on a phone, not just the browser
    a1.post(c(t, f"/calls/{call_id}/mute"), json={"on": False}, headers=csrf(a1))
    assert (
        a2.post(c(t, f"/calls/{call_id}/hold"), json={"on": True}, headers=csrf(a2)).status_code
        == 404
    )  # not their call

    # Consult a colleague: customer on hold, colleague dialled in (does not end the room).
    go_available(a2, t)
    res = a1.post(
        c(t, f"/calls/{call_id}/consult"),
        json={"action": "start", "target_type": "agent", "target_ref": user_id(a2)},
        headers=csrf(a1),
    )
    assert res.status_code == 200 and res.json()["status"] == "consulting", res.text
    leg2 = psid_to(fake, AGENT2_PHONE)
    assert fake.participants[leg2]["EndConferenceOnExit"] == "false"
    assert a2.get(c(t, "/workspace")).json()["presence"]["status"] == "on_call"
    early = a1.post(
        c(t, f"/calls/{call_id}/consult"), json={"action": "complete"}, headers=csrf(a1)
    )
    assert (
        early.status_code == 409
        and early.json()["error"]["code"] == "callcenter_consult_not_joined"
    )
    room_hook(
        cc,
        "conference",
        StatusCallbackEvent="participant-join",
        FriendlyName=name,
        ConferenceSid=CF,
        CallSid=leg2,
    )
    assert (
        a1.post(
            c(t, f"/calls/{call_id}/consult"), json={"action": "three_way"}, headers=csrf(a1)
        ).status_code
        == 200
    )
    assert (
        a1.get(c(t, "/workspace")).json()["current"]["room"]["customer_held"] is False
    )  # 3-way: everyone hears
    res = a1.post(c(t, f"/calls/{call_id}/consult"), json={"action": "complete"}, headers=csrf(a1))
    assert res.status_code == 200, res.text
    assert (CF, leg2, {"EndConferenceOnExit": "true"}) in fake.updates
    assert (CF, leg1, {"EndConferenceOnExit": "false"}) in fake.updates and leg1 in fake.removed
    assert a1.get(c(t, "/workspace")).json()["presence"]["status"] == "wrap_up"
    w2 = a2.get(c(t, "/workspace")).json()
    assert (
        w2["current"]["call_id"] == call_id and w2["presence"]["status"] == "on_call"
    )  # the call is now agent2's


@pytest.mark.db
def test_consult_cancel_and_unreachable_agent_requeues(
    cc: dict[str, Any], db_session: Session
) -> None:
    t, a1, a2, fake = cc["t"], cc["agent"], cc["agent2"], cc["fake"]
    setup_center(cc)
    set_bridge(a1, t)
    set_bridge(a2, t, AGENT2_PHONE)
    go_available(a1, t)
    sid = "CA" + "9" * 31 + "1"
    call_id, _leg1, _ = _connected(cc, sid, a1, "+14155550199")
    go_available(a2, t)
    a1.post(
        c(t, f"/calls/{call_id}/consult"),
        json={"action": "start", "target_type": "number", "target_ref": "+14155550144"},
        headers=csrf(a1),
    )
    leg = psid_to(fake, "+14155550144")
    assert (
        a1.post(
            c(t, f"/calls/{call_id}/consult"), json={"action": "cancel"}, headers=csrf(a1)
        ).status_code
        == 200
    )
    assert a1.get(c(t, "/workspace")).json()["current"]["room"]["customer_held"] is False
    assert fake.calls[leg]["status"] == "canceled"  # the still-ringing number was cancelled

    # A second caller; agent2 accepts but never answers their phone → back to the queue.
    sid2 = "CA" + "9" * 31 + "2"
    fake.ring(sid2)
    inbound(cc, sid2)
    tick()
    entry = a2.get(c(t, "/workspace")).json()["offers"][0]["entry_id"]
    a2.post(c(t, f"/offers/{entry}/accept"), headers=csrf(a2))
    leg2 = [k for k, v in fake.participants.items() if v["To"] == AGENT2_PHONE][-1]
    assert room_hook(cc, "conference", CallSid=leg2, CallStatus="no-answer").status_code == 204
    assert (
        db_session.execute(
            text("SELECT status FROM callcenter_queue_entries WHERE id = :i"), {"i": entry}
        ).scalar()
        == "waiting"
    )
    assert "Thanks for calling." in fake.twiml[sid2][-1]  # caller hears the queue again
    w2 = a2.get(c(t, "/workspace")).json()["presence"]
    assert w2["status"] == "busy" and w2["reason"] == "Did not answer an accepted call"


@pytest.mark.db
def test_monitoring_needs_disclosure_and_is_never_covert(cc: dict[str, Any]) -> None:
    t, o, a1, fake = cc["t"], cc["owner"], cc["agent"], cc["fake"]
    setup_center(cc)
    set_bridge(a1, t)
    set_bridge(o, t, OWNER_PHONE)
    go_available(a1, t)
    call_id, leg1, name = _connected(cc, "CA" + "5" * 31 + "1", a1, "+14155550199")
    off = o.put(c(t, f"/calls/{call_id}/monitor"), json={"mode": "listen"}, headers=csrf(o))
    assert (
        off.status_code == 403 and off.json()["error"]["code"] == "callcenter_monitoring_disabled"
    )
    st = o.get(c(t, "/settings")).json()
    bad = o.put(
        c(t, "/settings"),
        json={"version": st["version"], "monitoring_enabled": True},
        headers=csrf(o),
    )
    assert bad.json()["error"]["code"] == "callcenter_disclosure_required"
    ok = o.put(c(t, "/settings"), json={"version": st["version"], "monitoring_enabled": True,
                                        "recording_disclosure": "This call may be monitored for quality."}, headers=csrf(o))  # fmt: skip
    assert ok.status_code == 200 and ok.json()["monitoring_enabled"] is True
    assert (
        a1.put(
            c(t, f"/calls/{call_id}/monitor"), json={"mode": "listen"}, headers=csrf(a1)
        ).status_code
        == 403
    )  # agents can't

    res = o.put(c(t, f"/calls/{call_id}/monitor"), json={"mode": "listen"}, headers=csrf(o))
    assert res.status_code == 200, res.text
    sup = psid_to(fake, OWNER_PHONE)
    assert (
        fake.participants[sup]["Muted"] == "true"
        and fake.participants[sup]["EndConferenceOnExit"] == "false"
    )
    room_hook(
        cc,
        "conference",
        StatusCallbackEvent="participant-join",
        FriendlyName=name,
        ConferenceSid=CF,
        CallSid=sup,
    )
    o.put(c(t, f"/calls/{call_id}/monitor"), json={"mode": "whisper"}, headers=csrf(o))
    assert fake.updates[-1] == (
        CF,
        sup,
        {"Muted": "false", "Coaching": "true", "CallSidToCoach": leg1},
    )
    # The agent sees who is on the line.
    room = a1.get(c(t, "/workspace")).json()["current"]["room"]
    assert [x["monitor_mode"] for x in room["participants"] if x["role"] == "supervisor"] == [
        "whisper"
    ]
    assert any(e["type"] == "call.monitoring" for e in a1.get(c(t, "/events")).json()["events"])
    assert (
        o.put(c(t, f"/calls/{call_id}/monitor"), json={"mode": None}, headers=csrf(o)).status_code
        == 200
    )
    assert sup in fake.removed


@pytest.mark.db
def test_recording_disclosure_signed_playback_and_retention(
    cc: dict[str, Any], db_session: Session
) -> None:
    t, o, a1, fake = cc["t"], cc["owner"], cc["agent"], cc["fake"]
    setup_center(cc)
    st = o.get(c(t, "/settings")).json()
    o.put(c(t, "/settings"), json={"version": st["version"], "recording_policy": "all", "recording_retention_days": 7,
                                   "recording_disclosure": "This call is recorded for quality."}, headers=csrf(o))  # fmt: skip
    set_bridge(a1, t)
    go_available(a1, t)
    sid = "CA" + "4" * 31 + "1"
    call_id, _leg, _name = _connected(cc, sid, a1, "+14155550199")
    room = fake.twiml[sid][-1]
    assert (
        "<Say>This call is recorded for quality.</Say>" in room
        and 'record="record-from-start"' in room
    )  # told first
    rec_params = {
        "ConferenceSid": CF,
        "RecordingSid": "RE" + "1" * 32,
        "RecordingStatus": "completed",
        "RecordingDuration": "42",
    }
    assert room_hook(cc, "recording", **rec_params).status_code == 204
    assert (
        room_hook(cc, "recording", **{**rec_params, "RecordingDuration": "42"}).status_code == 204
    )  # retry: one row

    assert (
        a1.get(c(t, f"/calls/{call_id}/recordings")).status_code == 403
    )  # agents: no recording access by default
    items = o.get(c(t, f"/calls/{call_id}/recordings")).json()["items"]
    assert len(items) == 1 and items[0]["duration_s"] == 42 and "media_path" not in items[0]
    link = o.post(c(t, f"/recordings/{items[0]['id']}/link"), headers=csrf(o)).json()
    audio = o.get(link["url"])
    assert (
        audio.status_code == 200
        and audio.content == b"ID3-fake-audio"
        and audio.headers["cache-control"] == "no-store"
    )
    assert (
        o.get(link["url"].replace("dl=0", "dl=1")).status_code == 403
    )  # the signature covers download vs play
    assert o.get(link["url"][:-3] + "abc").status_code == 403
    audited = db_session.execute(
        text(
            "SELECT count(*) FROM tenant_audit_events WHERE event_type = 'callcenter.recording.played'"
        )
    ).scalar()
    assert audited == 1

    db_session.execute(
        text("UPDATE callcenter_recordings SET expires_at = now() - interval '1 minute'")
    )
    db_session.commit()
    tick()
    assert fake.deleted_recordings == ["RE" + "1" * 32]
    assert (
        db_session.execute(text("SELECT status FROM callcenter_recordings")).scalar() == "deleted"
    )
    assert o.get(c(t, f"/calls/{call_id}/recordings")).json()["items"][0]["status"] == "deleted"


@pytest.mark.db
def test_outbound_conference_call_and_legacy_provider(
    cc: dict[str, Any], db_session: Session
) -> None:
    t, a1, fake = cc["t"], cc["agent"], cc["fake"]
    setup_center(cc)
    set_bridge(a1, t)
    go_available(a1, t)
    res = a1.post(c(t, "/calls"), json={"channel": "phone_bridge", "provider_id": cc["p"]["id"], "from_number_id": cc["num"],
                                       "to": "+14155550133", "idempotency_key": uuid.uuid4().hex}, headers=csrf(a1))  # fmt: skip
    assert res.status_code == 201 and res.json()["channel"] == "conference", res.text
    assert "<Conference" in fake.last_create["Twiml"][0] and fake.last_create["To"] == [
        "+14155550133"
    ]
    assert psid_to(fake, "+14155550199")  # the agent's phone is dialled into the same room
    assert a1.get(c(t, "/workspace")).json()["presence"]["status"] == "on_call"

    # A provider that has not reported conference support keeps the plain dial, and says so.
    db_session.execute(
        text("UPDATE telephony_providers SET capabilities = capabilities - 'conference'")
    )
    db_session.commit()
    caps = a1.get(c(t, "/capabilities")).json()["items"]
    assert not caps["hold"]["supported"] and "Re-test" in caps["hold"]["reason"]
