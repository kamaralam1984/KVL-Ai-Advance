"""Request correlation ID and access logging middleware (pure ASGI)."""

from __future__ import annotations

import logging
import re
import time
import uuid

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import INTERNAL_ERROR_MESSAGE, error_body
from app.core.logging import request_id_var

REQUEST_ID_HEADER = "x-request-id"
_VALID_ID = re.compile(r"^[A-Za-z0-9._-]{8,128}$")
logger = logging.getLogger("kvl.request")


class RequestContextMiddleware:
    """Assigns a request ID (reusing a well-formed inbound one), echoes it in the
    response header and logs one structured line per request."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        inbound = dict(scope["headers"]).get(REQUEST_ID_HEADER.encode(), b"").decode("latin-1")
        request_id = inbound if _VALID_ID.match(inbound) else uuid.uuid4().hex
        token = request_id_var.set(request_id)
        start = time.perf_counter()
        status_code = 500
        response_started = False

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status_code = message["status"]
                headers = list(message.get("headers", []))
                headers.append((REQUEST_ID_HEADER.encode(), request_id.encode()))
                message["headers"] = headers
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            # Handled here (not by Starlette's outermost ServerErrorMiddleware) so the
            # request ID is still bound for both the log line and the response body.
            logger.exception(
                "unhandled_exception",
                extra={"method": scope.get("method"), "path": scope.get("path")},
            )
            if response_started:
                raise
            response = JSONResponse(
                status_code=500, content=error_body("internal_error", INTERNAL_ERROR_MESSAGE)
            )
            await response(scope, receive, send_wrapper)
        finally:
            # Query strings are deliberately not logged (may carry PII).
            logger.info(
                "http_request",
                extra={
                    "method": scope.get("method"),
                    "path": scope.get("path"),
                    "status": status_code,
                    "duration_ms": round((time.perf_counter() - start) * 1000, 2),
                },
            )
            request_id_var.reset(token)
