"""Security event recording (spec §7.7).

Each event is written to `security_events` (queryable audit trail) and emitted
as one structured log line. Details are allow-listed small values only: never
passwords, tokens, links, cookies or email addresses.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any, Final, Literal

from sqlalchemy.orm import Session

from app.core.client_info import ClientInfo
from app.core.logging import redact, request_id_var
from app.db.models import SecurityEvent

logger = logging.getLogger("kvl.security")

Outcome = Literal["success", "failure"]

EVENT_TYPES: Final = frozenset(
    {
        "registration",
        "email_verification",
        "verification_resend",
        "login",
        "logout",
        "password_reset_request",
        "password_reset_complete",
        "password_change",
        "session_revoked",
        "sessions_revoked_all",
        "role_assigned",
        "role_removed",
        "email_delivery",
        "tenant_status_changed",
        "billing_catalog_changed",
        "billing_admin_action",
        "mfa_changed",
        "mfa_verify",
        "platform_security_action",
    }
)


def record_event(
    db: Session,
    event_type: str,
    outcome: Outcome,
    *,
    user_id: uuid.UUID | None = None,
    actor_user_id: uuid.UUID | None = None,
    client: ClientInfo | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Stage an event on the caller's transaction (committed with the action)."""
    if event_type not in EVENT_TYPES:
        raise ValueError(f"Unknown security event type: {event_type}")
    safe_details = redact(details or {})
    db.add(
        SecurityEvent(
            event_type=event_type,
            outcome=outcome,
            user_id=user_id,
            actor_user_id=actor_user_id,
            ip_address=client.ip if client else None,
            user_agent=client.user_agent if client else None,
            request_id=request_id_var.get(),
            details=safe_details,
        )
    )
    logger.info(
        "security_event",
        extra={
            "event_type": event_type,
            "outcome": outcome,
            "user_id": str(user_id) if user_id else None,
            "actor_user_id": str(actor_user_id) if actor_user_id else None,
            "details": safe_details,
        },
    )
