"""Structured JSON logging with request correlation and secret redaction."""

from __future__ import annotations

import json
import logging
import re
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)

# Field names whose values must never be written to logs.
SENSITIVE_KEYS = frozenset(
    {
        "password",
        "passwd",
        "secret",
        "token",
        "access_token",
        "refresh_token",
        "api_key",
        "apikey",
        "authorization",
        "cookie",
        "set-cookie",
        "database_url",
        "dsn",
    }
)
REDACTED = "[REDACTED]"

# "color_message" is uvicorn's ANSI-coloured duplicate of the message.
_RESERVED = set(vars(logging.makeLogRecord({})).keys()) | {"message", "asctime", "color_message"}


# E.164-style phone numbers in free text (spec Phase 6 §17): keep country prefix + last 2.
_PHONE_RE = re.compile(r"(?<![\d+])\+(\d{1,2})(\d{4,11})(\d{2})(?!\d)")


def mask_phones(text: str) -> str:
    return _PHONE_RE.sub(lambda m: f"+{m.group(1)}{'•' * len(m.group(2))}{m.group(3)}", text)


def redact(value: Any) -> Any:
    """Recursively replace values of sensitive keys and mask phone numbers in strings."""
    if isinstance(value, str):
        return mask_phones(value)
    if isinstance(value, dict):
        return {
            k: (REDACTED if str(k).lower() in SENSITIVE_KEYS else redact(v))
            for k, v in value.items()
        }
    if isinstance(value, list | tuple):
        return [redact(v) for v in value]
    return value


class JsonFormatter(logging.Formatter):
    def __init__(self, service: str) -> None:
        super().__init__()
        self.service = service

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "service": self.service,
            "logger": record.name,
            "event": mask_phones(record.getMessage()),
        }
        rid = request_id_var.get()
        if rid:
            payload["request_id"] = rid
        extras = {k: v for k, v in vars(record).items() if k not in _RESERVED}
        payload.update(redact(extras))
        if record.exc_info:
            payload["exception"] = mask_phones(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


class TextFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        rid = request_id_var.get()
        extras = redact({k: v for k, v in vars(record).items() if k not in _RESERVED})
        base = f"{record.levelname:<8} {record.name}: {mask_phones(record.getMessage())}"
        if rid:
            base += f" request_id={rid}"
        if extras:
            base += " " + " ".join(f"{k}={v}" for k, v in extras.items())
        if record.exc_info:
            base += "\n" + self.formatException(record.exc_info)
        return base


def configure_logging(level: str, service: str, json_output: bool = True) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter(service) if json_output else TextFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    # Uvicorn's access log is replaced by our request middleware.
    logging.getLogger("uvicorn.access").disabled = True
    for name in ("uvicorn", "uvicorn.error"):
        logging.getLogger(name).handlers[:] = []
        logging.getLogger(name).propagate = True
