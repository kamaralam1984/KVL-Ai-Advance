"""Provider adapter contract (spec §5). Core code never calls provider SDKs/APIs
directly — only through this interface, with normalised results and errors."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, Protocol

ErrorCode = Literal[
    "auth_failed",
    "forbidden",
    "not_found",
    "rate_limited",
    "timeout",
    "unavailable",
    "invalid_request",
    "invalid_destination",
    "invalid_caller",
    "account_suspended",
    "unsupported",
]
# Errors after which the provider-side outcome of a write is unknown.
AMBIGUOUS: frozenset[str] = frozenset({"timeout", "unavailable"})


class ProviderError(Exception):
    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        provider_code: str | None = None,
        retry_after_s: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.provider_code = provider_code
        self.retry_after_s = retry_after_s

    @property
    def ambiguous(self) -> bool:
        return self.code in AMBIGUOUS


@dataclass(frozen=True)
class Capabilities:
    outbound_calls: bool
    inbound_calls: bool
    hangup: bool
    number_listing: bool
    status_callbacks: bool
    call_lookup: bool
    recording_metadata: bool
    # Phase 7 manual-dialer channels.
    phone_bridge: bool = False
    softphone: bool = False
    # Phase 8: bidirectional real-time call audio for the AI voice engine.
    media_streams: bool = False
    # Phase 15: conference rooms with participant control (hold, mute, consult, 3-way,
    # supervisor listen / whisper / barge) and conference recording.
    conference: bool = False
    recording: bool = False

    def as_dict(self) -> dict[str, bool]:
        return dict(self.__dict__)


@dataclass(frozen=True)
class AccountStatus:
    ok: bool
    status: str  # provider's own word, e.g. active / suspended
    account_type: str | None = None  # e.g. Trial / Full
    display_name: str | None = None


@dataclass(frozen=True)
class NumberInfo:
    resource_id: str
    number_e164: str | None
    label: str | None
    voice: bool
    inbound: bool
    outbound: bool
    country: str | None = None
    number_type: str | None = None


@dataclass(frozen=True)
class CallRequest:
    from_e164: str
    to_e164: str
    status_callback_url: str
    twiml_say: str = ""
    timeout_s: int = 30
    # Phase 7 phone bridge: after the agent answers, dial this customer number.
    bridge_to_e164: str | None = None
    # Phase 8 AI voice: complete TwiML for the answered call (media-stream connect).
    twiml: str | None = None


@dataclass(frozen=True)
class ParticipantRequest:
    """Phase 15: dial someone into a conference room."""

    from_e164: str
    to: str  # E.164 number or "client:<identity>"
    label: str
    status_callback_url: str
    start_conference_on_enter: bool = True
    end_conference_on_exit: bool = False
    muted: bool = False
    coaching: bool = False
    call_sid_to_coach: str | None = None
    timeout_s: int = 25


@dataclass(frozen=True)
class SoftphoneCredentials:
    api_key_sid: str
    api_key_secret: str
    app_sid: str


@dataclass(frozen=True)
class CallInfo:
    provider_call_id: str
    provider_status: str
    normalized_status: str
    started_at: datetime | None = None
    ended_at: datetime | None = None
    duration_s: int | None = None
    to_e164: str | None = None
    from_e164: str | None = None
    created_at: datetime | None = None


@dataclass(frozen=True)
class WebhookEvent:
    provider_event_id: str
    provider_call_id: str | None
    event_type: str
    provider_status: str | None
    normalized_status: str | None
    provider_timestamp: datetime | None
    sequence: int | None
    duration_s: int | None
    error_code: str | None
    redacted: dict[str, Any] = field(default_factory=dict)
    # Set on the customer leg of a bridge/softphone call (its parent is the agent leg).
    parent_call_id: str | None = None


class ProviderAdapter(Protocol):
    key: str

    def validate_credentials(self) -> AccountStatus: ...
    def get_capabilities(self) -> Capabilities: ...
    def list_numbers(self) -> list[NumberInfo]: ...
    def initiate_call(self, req: CallRequest) -> CallInfo: ...
    def get_call_status(self, provider_call_id: str) -> CallInfo: ...
    def find_calls(self, *, to_e164: str, from_e164: str, after: datetime) -> list[CallInfo]: ...
    def hangup_call(self, provider_call_id: str, current_status: str) -> CallInfo: ...
    def verify_webhook(self, url: str, params: dict[str, str], headers: dict[str, str]) -> bool: ...
    def parse_webhook(self, params: dict[str, str]) -> WebhookEvent: ...
    def list_child_calls(self, parent_call_id: str) -> list[CallInfo]: ...
    def provision_softphone(
        self, *, name: str, voice_url: str, status_callback_url: str
    ) -> SoftphoneCredentials: ...
    # Phase 15 call center: steer a live call (accept from queue, blind transfer) and
    # point a number's incoming calls at our signed inbound webhook.
    def update_call_twiml(self, provider_call_id: str, twiml: str) -> CallInfo: ...
    def configure_inbound(
        self, *, number_resource_id: str, voice_url: str, status_callback_url: str
    ) -> None: ...
    # Phase 15 conference topology.
    def add_participant(self, conference: str, req: ParticipantRequest) -> str: ...
    def update_participant(self, conference_sid: str, call_sid: str, **fields: Any) -> None: ...
    def remove_participant(self, conference_sid: str, call_sid: str) -> None: ...
    def find_conference(self, name: str) -> str | None: ...
    def end_conference(self, conference_sid: str) -> None: ...
    def fetch_recording(self, recording_sid: str) -> bytes: ...
    def delete_recording(self, recording_sid: str) -> None: ...
    def remove_softphone(self, *, api_key_sid: str, app_sid: str) -> None: ...
