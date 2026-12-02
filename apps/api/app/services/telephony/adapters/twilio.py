"""Twilio Programmable Voice adapter (REST API 2010-04-01).

Implements the provider contract against Twilio's documented HTTP API with httpx
(no vendor SDK): Basic auth (Account SID + Auth Token), form-encoded writes,
JSON responses, and webhook signatures (X-Twilio-Signature = base64 HMAC-SHA1 of
the full callback URL + sorted POST params, keyed by the Auth Token).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any, Final
from urllib.parse import quote

import httpx

from app.services.telephony.adapters.base import (
    AccountStatus,
    CallInfo,
    CallRequest,
    Capabilities,
    NumberInfo,
    ParticipantRequest,
    ProviderError,
    SoftphoneCredentials,
    WebhookEvent,
)

STATUS_MAP: Final[dict[str, str]] = {
    "queued": "queued",
    "initiated": "initiating",
    "ringing": "ringing",
    "in-progress": "in_progress",
    "completed": "completed",
    "busy": "busy",
    "no-answer": "no_answer",
    "failed": "failed",
    "canceled": "cancelled",
}
INVALID_DESTINATION: Final = {"21211", "21214", "21215", "21217", "13224", "13223"}
INVALID_CALLER: Final = {"21210", "21212", "21213", "21606"}
MAX_NUMBER_PAGES: Final = 10
REDACT_KEYS: Final = {"To", "From", "Called", "Caller", "ForwardedFrom", "CallerName"}


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return parsedate_to_datetime(value).astimezone(UTC)
    except (TypeError, ValueError):
        try:
            return datetime.fromisoformat(value).astimezone(UTC)
        except ValueError:
            return None


def _int(value: Any) -> int | None:
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def mask_e164(value: str | None) -> str | None:
    if not value:
        return None
    return f"{value[:3]}{'•' * max(0, len(value) - 5)}{value[-2:]}"


class TwilioAdapter:
    key = "twilio"
    PUBLIC_FIELDS: Final = ("account_sid",)
    SECRET_FIELDS: Final = ("auth_token",)

    def __init__(
        self,
        *,
        account_sid: str,
        auth_token: str,
        base_url: str,
        timeout_s: float,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.account_sid = account_sid
        self._token = auth_token
        self._client = httpx.Client(
            base_url=f"{base_url.rstrip('/')}/2010-04-01/Accounts",
            auth=(account_sid, auth_token),
            timeout=httpx.Timeout(timeout_s, connect=min(5.0, timeout_s)),
            transport=transport,
            headers={"Accept": "application/json", "User-Agent": "kvl-ai-call/telephony"},
        )

    # ------------------------------------------------------------------ http

    def _request(
        self, method: str, path: str, *, data: Any = None, params: Any = None, retries: int = 0
    ) -> dict[str, Any]:
        """Reads may retry (bounded); writes never retry here (ambiguity → caller reconciles)."""
        attempt = 0
        while True:
            try:
                # Account-relative paths (".json", "/Calls.json") → /Accounts/{sid}.json etc.
                res = self._client.request(
                    method, f"/{self.account_sid}{path}", data=data, params=params
                )
            except httpx.TimeoutException:
                if attempt < retries:
                    attempt += 1
                    continue
                raise ProviderError("timeout", "Twilio did not respond in time.") from None
            except httpx.HTTPError:
                if attempt < retries:
                    attempt += 1
                    continue
                raise ProviderError("unavailable", "Twilio could not be reached.") from None
            if res.status_code >= 500 and attempt < retries:
                attempt += 1
                continue
            return self._handle(res)

    def _handle(self, res: httpx.Response) -> dict[str, Any]:
        if res.status_code == 204:
            return {}
        if res.status_code < 400:
            try:
                body = res.json()
            except ValueError:
                raise ProviderError(
                    "unavailable", "Twilio returned an unreadable response."
                ) from None
            return body if isinstance(body, dict) else {}
        try:
            err = res.json()
        except ValueError:
            err = {}
        code = str(err.get("code") or "")
        if res.status_code == 401:
            raise ProviderError(
                "auth_failed", "Twilio rejected the Account SID or Auth Token.", provider_code=code
            )
        if res.status_code == 403:
            raise ProviderError(
                "forbidden", "Twilio refused this request for the account.", provider_code=code
            )
        if res.status_code == 404:
            raise ProviderError("not_found", "Twilio has no such resource.", provider_code=code)
        if res.status_code == 429:
            retry = _int(res.headers.get("Retry-After"))
            raise ProviderError(
                "rate_limited",
                "Twilio rate limit reached.",
                provider_code=code,
                retry_after_s=retry,
            )
        if res.status_code >= 500:
            raise ProviderError(
                "unavailable", "Twilio is temporarily unavailable.", provider_code=code
            )
        if code in INVALID_DESTINATION:
            raise ProviderError(
                "invalid_destination", "Twilio cannot call this destination.", provider_code=code
            )
        if code in INVALID_CALLER:
            raise ProviderError(
                "invalid_caller",
                "The caller number is not valid for this Twilio account.",
                provider_code=code,
            )
        raise ProviderError("invalid_request", "Twilio rejected the request.", provider_code=code)

    # ------------------------------------------------------------------ contract

    def validate_credentials(self) -> AccountStatus:
        body = self._request("GET", ".json", retries=1)
        status = str(body.get("status") or "unknown")
        if status != "active":
            raise ProviderError("account_suspended", f"The Twilio account is {status}.")
        return AccountStatus(
            ok=True,
            status=status,
            account_type=body.get("type"),
            display_name=body.get("friendly_name"),
        )

    def get_capabilities(self) -> Capabilities:
        return Capabilities(
            outbound_calls=True,
            inbound_calls=True,
            hangup=True,
            number_listing=True,
            status_callbacks=True,
            call_lookup=True,
            recording_metadata=True,
            phone_bridge=True,
            softphone=True,
            media_streams=True,  # <Connect><Stream> bidirectional Media Streams
            conference=True,  # <Conference> + Participants API (hold, coach, mute)
            recording=True,  # conference recording + Recordings API
        )

    def list_numbers(self) -> list[NumberInfo]:
        out: list[NumberInfo] = []
        path: str | None = "/IncomingPhoneNumbers.json"
        params: dict[str, Any] | None = {"PageSize": 100}
        for _ in range(MAX_NUMBER_PAGES):
            if not path:
                break
            body = self._request("GET", path, params=params, retries=1)
            for n in body.get("incoming_phone_numbers") or []:
                caps = n.get("capabilities") or {}
                voice = bool(caps.get("voice"))
                out.append(
                    NumberInfo(
                        resource_id=str(n.get("sid")),
                        number_e164=n.get("phone_number"),
                        label=n.get("friendly_name"),
                        voice=voice,
                        inbound=voice,
                        outbound=voice,
                        country=n.get("iso_country"),
                        number_type=n.get("address_requirements") and None,
                    )
                )
            nxt = body.get("next_page_uri")
            path, params = (
                (nxt.split(f"/Accounts/{self.account_sid}", 1)[-1], None) if nxt else (None, None)
            )
        return out

    def _call_info(self, body: dict[str, Any]) -> CallInfo:
        raw = str(body.get("status") or "")
        return CallInfo(
            provider_call_id=str(body.get("sid")),
            provider_status=raw,
            normalized_status=STATUS_MAP.get(raw, "unknown"),
            started_at=_parse_dt(body.get("start_time")),
            ended_at=_parse_dt(body.get("end_time")),
            duration_s=_int(body.get("duration")),
            to_e164=body.get("to"),
            from_e164=body.get("from"),
            created_at=_parse_dt(body.get("date_created")),
        )

    def initiate_call(self, req: CallRequest) -> CallInfo:
        if req.twiml:
            twiml = req.twiml  # built by our own code (escaped), never from user input
        elif req.bridge_to_e164:
            # Phone bridge: this call rings the agent; on answer, Twilio dials the customer
            # as a child leg that reports its own status to the same signed callback.
            twiml = dial_twiml(
                caller_id=req.from_e164,
                to_e164=req.bridge_to_e164,
                status_callback_url=req.status_callback_url,
                announce="Connecting your call.",
            )
        else:
            twiml = f"<Response><Say>{_xml_escape(req.twiml_say)}</Say><Hangup/></Response>"
        data = {
            "To": req.to_e164,
            "From": req.from_e164,
            "Twiml": twiml,
            "Timeout": str(req.timeout_s),
            "StatusCallback": req.status_callback_url,
            "StatusCallbackMethod": "POST",
            "StatusCallbackEvent": ["initiated", "ringing", "answered", "completed"],
        }
        return self._call_info(self._request("POST", "/Calls.json", data=data))  # never retried

    def get_call_status(self, provider_call_id: str) -> CallInfo:
        return self._call_info(self._request("GET", f"/Calls/{provider_call_id}.json", retries=2))

    def find_calls(self, *, to_e164: str, from_e164: str, after: datetime) -> list[CallInfo]:
        body = self._request(
            "GET",
            "/Calls.json",
            params={
                "To": to_e164,
                "From": from_e164,
                "StartTime>": after.date().isoformat(),
                "PageSize": 20,
            },
            retries=2,
        )
        calls = [self._call_info(c) for c in body.get("calls") or []]
        return [c for c in calls if c.created_at is None or c.created_at >= after]

    def list_child_calls(self, parent_call_id: str) -> list[CallInfo]:
        body = self._request(
            "GET", "/Calls.json", params={"ParentCallSid": parent_call_id, "PageSize": 5}, retries=2
        )
        return [self._call_info(c) for c in body.get("calls") or []]

    def provision_softphone(
        self, *, name: str, voice_url: str, status_callback_url: str
    ) -> SoftphoneCredentials:
        """Creates an API key (secret returned once) and a TwiML App whose Voice URL is our
        signed voice webhook. Writes are not retried; on a partial failure the key is removed."""
        key = self._request("POST", "/Keys.json", data={"FriendlyName": name[:64]})
        key_sid, secret = str(key.get("sid") or ""), str(key.get("secret") or "")
        if not key_sid.startswith("SK") or not secret:
            raise ProviderError("unavailable", "Twilio did not return an API key.")
        try:
            app = self._request(
                "POST",
                "/Applications.json",
                data={
                    "FriendlyName": name[:64],
                    "VoiceUrl": voice_url,
                    "VoiceMethod": "POST",
                    "StatusCallback": status_callback_url,
                    "StatusCallbackMethod": "POST",
                },
            )
        except ProviderError:
            self._safe_delete(f"/Keys/{key_sid}.json")
            raise
        app_sid = str(app.get("sid") or "")
        if not app_sid.startswith("AP"):
            self._safe_delete(f"/Keys/{key_sid}.json")
            raise ProviderError("unavailable", "Twilio did not return a TwiML App.")
        return SoftphoneCredentials(api_key_sid=key_sid, api_key_secret=secret, app_sid=app_sid)

    def remove_softphone(self, *, api_key_sid: str, app_sid: str) -> None:
        self._safe_delete(f"/Applications/{app_sid}.json")
        self._safe_delete(f"/Keys/{api_key_sid}.json")

    def _safe_delete(self, path: str) -> None:
        try:
            self._request("DELETE", path)
        except ProviderError as exc:
            if exc.code != "not_found":
                raise

    def hangup_call(self, provider_call_id: str, current_status: str) -> CallInfo:
        target = (
            "canceled" if current_status in ("queued", "initiating", "ringing") else "completed"
        )
        return self._call_info(
            self._request("POST", f"/Calls/{provider_call_id}.json", data={"Status": target})
        )

    def update_call_twiml(self, provider_call_id: str, twiml: str) -> CallInfo:
        """Replace what a live call is doing (Twilio "modify call" with inline TwiML)."""
        return self._call_info(
            self._request("POST", f"/Calls/{provider_call_id}.json", data={"Twiml": twiml})
        )

    def configure_inbound(
        self, *, number_resource_id: str, voice_url: str, status_callback_url: str
    ) -> None:
        """Send this number's incoming calls to our signed inbound webhook."""
        self._request(
            "POST",
            f"/IncomingPhoneNumbers/{number_resource_id}.json",
            data={
                "VoiceUrl": voice_url,
                "VoiceMethod": "POST",
                "StatusCallback": status_callback_url,
                "StatusCallbackMethod": "POST",
            },
        )

    # ------------------------------------------------------------------ conference (Phase 15)

    def add_participant(self, conference: str, req: ParticipantRequest) -> str:
        """Dial `req.to` into the named conference (created on first join). Returns the
        participant's call SID. Status events of that call go to `status_callback_url`."""
        data: dict[str, Any] = {
            "From": req.from_e164,
            "To": req.to,
            "Label": req.label,
            "StartConferenceOnEnter": _tf(req.start_conference_on_enter),
            "EndConferenceOnExit": _tf(req.end_conference_on_exit),
            "Muted": _tf(req.muted),
            "Beep": "false",
            "Timeout": str(req.timeout_s),
            "StatusCallback": req.status_callback_url,
            "StatusCallbackMethod": "POST",
            "StatusCallbackEvent": ["initiated", "ringing", "answered", "completed"],
        }
        if req.coaching and req.call_sid_to_coach:
            data.update(Coaching="true", CallSidToCoach=req.call_sid_to_coach)
        body = self._request(
            "POST", f"/Conferences/{quote(conference, safe='')}/Participants.json", data=data
        )
        sid = body.get("call_sid")
        if not sid:
            raise ProviderError("unavailable", "Twilio did not return the participant call.")
        return str(sid)

    def update_participant(self, conference_sid: str, call_sid: str, **fields: Any) -> None:
        """Fields: hold, muted, coaching, call_sid_to_coach, end_conference_on_exit."""
        names = {
            "hold": "Hold",
            "muted": "Muted",
            "coaching": "Coaching",
            "call_sid_to_coach": "CallSidToCoach",
            "end_conference_on_exit": "EndConferenceOnExit",
        }
        data = {
            names[k]: (_tf(v) if isinstance(v, bool) else str(v))
            for k, v in fields.items()
            if v is not None
        }
        if fields.get("hold"):
            data["HoldUrl"] = HOLD_MUSIC_URL
            data["HoldMethod"] = "GET"
        self._request(
            "POST", f"/Conferences/{conference_sid}/Participants/{call_sid}.json", data=data
        )

    def remove_participant(self, conference_sid: str, call_sid: str) -> None:
        self._request("DELETE", f"/Conferences/{conference_sid}/Participants/{call_sid}.json")

    def find_conference(self, name: str) -> str | None:
        body = self._request(
            "GET",
            "/Conferences.json",
            params={"FriendlyName": name, "Status": "in-progress"},
            retries=1,
        )
        items = body.get("conferences") or []
        return str(items[0]["sid"]) if items else None

    def end_conference(self, conference_sid: str) -> None:
        self._request("POST", f"/Conferences/{conference_sid}.json", data={"Status": "completed"})

    def fetch_recording(self, recording_sid: str) -> bytes:
        """The recording audio (MP3). Streamed to permitted users; never stored by KVL."""
        try:
            res = self._client.request("GET", f"/{self.account_sid}/Recordings/{recording_sid}.mp3")
        except httpx.HTTPError:
            raise ProviderError("unavailable", "Twilio could not be reached.") from None
        if res.status_code >= 400:
            self._handle(res)
        return res.content

    def delete_recording(self, recording_sid: str) -> None:
        self._request("DELETE", f"/Recordings/{recording_sid}.json")

    def verify_webhook(self, url: str, params: dict[str, str], headers: dict[str, str]) -> bool:
        signature = headers.get("x-twilio-signature", "")
        if not signature:
            return False
        payload = url + "".join(f"{k}{params[k]}" for k in sorted(params))
        digest = hmac.new(self._token.encode(), payload.encode(), hashlib.sha1).digest()
        return hmac.compare_digest(base64.b64encode(digest).decode(), signature)

    @staticmethod
    def parse_webhook(params: dict[str, str]) -> WebhookEvent:
        """Credential-free: call only after verify_webhook succeeded (or on stored events)."""
        raw = params.get("CallStatus")
        normalized = STATUS_MAP.get(raw or "", "unknown") if raw else None
        seq = _int(params.get("SequenceNumber"))
        call_sid = params.get("CallSid")
        event_id = f"{call_sid}:{seq if seq is not None else raw}"
        redacted = {
            k: (mask_e164(v) if k in REDACT_KEYS else v)
            for k, v in params.items()
            if k
            in {
                "CallSid",
                "CallStatus",
                "SequenceNumber",
                "Timestamp",
                "CallDuration",
                "Direction",
                "ErrorCode",
                "AnsweredBy",
                "To",
                "From",
                "ApiVersion",
                "ParentCallSid",
            }
        }
        from app.services.telephony.lifecycle import EVENT_FOR_STATUS

        return WebhookEvent(
            provider_event_id=event_id[:120],
            provider_call_id=call_sid,
            event_type=EVENT_FOR_STATUS.get(normalized or "", "call.event"),
            provider_status=raw,
            normalized_status=normalized,
            provider_timestamp=_parse_dt(params.get("Timestamp")),
            sequence=seq,
            duration_s=_int(params.get("CallDuration")),
            error_code=params.get("ErrorCode") or None,
            redacted=redacted,
            parent_call_id=params.get("ParentCallSid") or None,
        )

    def close(self) -> None:
        self._client.close()


def _xml_escape(text: str) -> str:
    return (
        text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    )


def dial_twiml(
    *, caller_id: str, to_e164: str, status_callback_url: str, announce: str | None = None
) -> str:
    """TwiML that connects the current (agent) leg to the customer. The customer leg's
    status events go to our signed callback, so its lifecycle is tracked like any call."""
    say = f"<Say>{_xml_escape(announce)}</Say>" if announce else ""
    return (
        f"<Response>{say}"
        f'<Dial callerId="{_xml_escape(caller_id)}" timeout="30" answerOnBridge="true">'
        f'<Number statusCallback="{_xml_escape(status_callback_url)}" '
        'statusCallbackMethod="POST" '
        'statusCallbackEvent="initiated ringing answered completed">'
        f"{_xml_escape(to_e164)}</Number></Dial></Response>"
    )


def reject_twiml(message: str) -> str:
    return f"<Response><Say>{_xml_escape(message)}</Say><Hangup/></Response>"


# Twilio-hosted hold music (public, provided by Twilio for exactly this purpose).
HOLD_MUSIC_URL = "http://com.twilio.sounds.music.s3.amazonaws.com/MARKOVICHAMP-Borghestral.mp3"


def queue_hold_twiml(greeting: str) -> str:
    """Caller waits in a call-center queue: greeting, then hold music until an agent
    accepts (the API then replaces this TwiML with a <Dial> to the agent)."""
    say = f"<Say>{_xml_escape(greeting)}</Say>" if greeting else ""
    return f'<Response>{say}<Play loop="0">{HOLD_MUSIC_URL}</Play></Response>'


def _tf(v: bool) -> str:
    return "true" if v else "false"


def conference_twiml(
    name: str,
    *,
    status_callback_url: str,
    say: str | None = None,
    record: bool = False,
    recording_callback_url: str | None = None,
    start_on_enter: bool = False,
    end_on_exit: bool = True,
) -> str:
    """Put the current call (the customer) into a conference room. The caller hears hold
    music until an agent joins; when the caller leaves, the room ends."""
    rec = ""
    if record and recording_callback_url:
        rec = (
            ' record="record-from-start"'
            f' recordingStatusCallback="{_xml_escape(recording_callback_url)}"'
            ' recordingStatusCallbackEvent="in-progress completed failed"'
        )
    pre = f"<Say>{_xml_escape(say)}</Say>" if say else ""
    return (
        f"<Response>{pre}<Dial><Conference"
        f' startConferenceOnEnter="{_tf(start_on_enter)}" endConferenceOnExit="{_tf(end_on_exit)}"'
        f' beep="false" waitUrl="{HOLD_MUSIC_URL}" waitMethod="GET"'
        f' statusCallback="{_xml_escape(status_callback_url)}"'
        ' statusCallbackEvent="start end join leave hold mute"'
        f"{rec}>{_xml_escape(name)}</Conference></Dial></Response>"
    )


def connect_agent_twiml(
    *, caller_id: str, agent_phone: str | None, client_identity: str | None
) -> str:
    """Bridge the waiting caller to the accepting agent (their phone or browser softphone)."""
    target = (
        f"<Client>{_xml_escape(client_identity)}</Client>"
        if client_identity
        else f"<Number>{_xml_escape(agent_phone or '')}</Number>"
    )
    return (
        f'<Response><Dial callerId="{_xml_escape(caller_id)}" timeout="20">{target}</Dial>'
        "<Say>The agent could not be reached. Please call again later.</Say><Hangup/></Response>"
    )


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def access_token(
    *,
    account_sid: str,
    api_key_sid: str,
    api_key_secret: str,
    app_sid: str,
    identity: str,
    ttl_s: int = 3600,
    now: int | None = None,
    incoming: bool = False,
) -> str:
    """Twilio Access Token (JWT, HS256) with a Voice grant for one TwiML App. Outgoing
    only for the Phase 7 dialer; `incoming` lets a call-center agent's browser receive
    the queue calls they accepted (Phase 15, `<Dial><Client>`)."""
    issued = int(now if now is not None else time.time())
    header = {"typ": "JWT", "alg": "HS256", "cty": "twilio-fpa;v=1"}
    payload = {
        "jti": f"{api_key_sid}-{issued}",
        "iss": api_key_sid,
        "sub": account_sid,
        "iat": issued,
        "nbf": issued,
        "exp": issued + ttl_s,
        "grants": {
            "identity": identity,
            "voice": {"incoming": {"allow": incoming}, "outgoing": {"application_sid": app_sid}},
        },
    }
    signing = ".".join(
        _b64url(json.dumps(part, separators=(",", ":")).encode()) for part in (header, payload)
    )
    sig = hmac.new(api_key_secret.encode(), signing.encode(), hashlib.sha256).digest()
    return f"{signing}.{_b64url(sig)}"
