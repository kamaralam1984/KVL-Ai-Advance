"""Transactional email (ADR-203).

Backends:
- smtp     : real delivery (Mailpit locally, a provider's SMTP relay in production)
- memory   : in-process outbox for automated tests only
- disabled : drops messages (logs the template name only)

Emails are sent after the HTTP response (FastAPI background task) so delivery
latency or failure never changes the response, which would leak account state.
Recipient addresses, links and tokens are never logged.
"""

from __future__ import annotations

import logging
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import make_msgid
from typing import Final

from app.core.config import Settings, get_settings

logger = logging.getLogger("kvl.email")


@dataclass(frozen=True)
class OutgoingEmail:
    to: str
    subject: str
    text: str
    html: str
    template: str


# Test-only outbox for the "memory" backend.
MEMORY_OUTBOX: Final[list[OutgoingEmail]] = []


def _deliver_smtp(settings: Settings, msg: OutgoingEmail) -> None:
    em = EmailMessage()
    em["From"] = settings.email_from
    em["To"] = msg.to
    em["Subject"] = msg.subject
    em["Message-ID"] = make_msgid(domain="kvl-ai-call")
    em.set_content(msg.text)
    em.add_alternative(msg.html, subtype="html")

    context = ssl.create_default_context()
    smtp: smtplib.SMTP
    if settings.smtp_security == "ssl":
        smtp = smtplib.SMTP_SSL(
            settings.smtp_host, settings.smtp_port, timeout=settings.smtp_timeout_s, context=context
        )
    else:
        smtp = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=settings.smtp_timeout_s)
    with smtp:
        if settings.smtp_security == "starttls":
            smtp.starttls(context=context)
        if settings.smtp_username and settings.smtp_password:
            smtp.login(settings.smtp_username, settings.smtp_password.get_secret_value())
        smtp.send_message(em)


def send_email(msg: OutgoingEmail, user_id: str | None = None) -> bool:
    """Deliver one message. Never raises: failures are logged without PII."""
    settings = get_settings()
    try:
        if settings.email_backend == "memory":
            MEMORY_OUTBOX.append(msg)
        elif settings.email_backend == "smtp":
            _deliver_smtp(settings, msg)
        else:
            logger.info("email_dropped", extra={"template": msg.template, "user_id": user_id})
            return False
    except Exception as exc:
        logger.error(
            "email_delivery_failed",
            extra={"template": msg.template, "user_id": user_id, "error_type": type(exc).__name__},
        )
        return False
    logger.info("email_sent", extra={"template": msg.template, "user_id": user_id})
    return True
