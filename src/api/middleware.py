"""ASGI middleware: request id + access log + last-resort error body, and a body-size limit.

Both are plain ASGI middleware (no BaseHTTPMiddleware), so the background triage task and
streaming responses are unaffected.
"""

from __future__ import annotations

import re
import time
import uuid

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from config.logger import get_logger, request_id_ctx
from src.api.error_handlers import INTERNAL_ERROR_MESSAGE, error_response

logger = get_logger("src.api.access")

REQUEST_ID_HEADER = "X-Request-ID"
_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
MS_PER_SECOND = 1000


def _header(scope: Scope, name: bytes) -> str | None:
    for key, value in scope.get("headers", []):
        if key.lower() == name:
            return value.decode("latin-1")
    return None


class RequestContextMiddleware:
    """Assign a request id (reused from X-Request-ID when valid), return it as a header,
    log one access line per request, and turn unexpected errors into the standard body."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        incoming = _header(scope, REQUEST_ID_HEADER.lower().encode())
        request_id = (
            incoming if incoming and _VALID_REQUEST_ID.match(incoming) else uuid.uuid4().hex
        )
        scope.setdefault("state", {})["request_id"] = request_id
        token = request_id_ctx.set(request_id)
        started = time.perf_counter()
        status = {"code": 500, "sent": False}

        async def send_with_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
                status["sent"] = True
                MutableHeaders(scope=message).append(REQUEST_ID_HEADER, request_id)
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        except Exception:
            logger.exception("unhandled error on %s %s", scope.get("method"), scope.get("path"))
            if status["sent"]:
                raise
            response = error_response(500, "internal_error", INTERNAL_ERROR_MESSAGE, request_id)
            await response(scope, receive, send_with_id)
        finally:
            logger.info(
                "%s %s -> %d in %.1f ms",
                scope.get("method"),
                scope.get("path"),
                status["code"],
                (time.perf_counter() - started) * MS_PER_SECOND,
            )
            request_id_ctx.reset(token)


class _BodyTooLarge(Exception):
    """Raised while reading a request body that exceeds the limit."""


class BodySizeLimitMiddleware:
    """Reject request bodies larger than `max_bytes` with 413 payload_too_large."""

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def _reject(self, scope: Scope, receive: Receive, send: Send) -> None:
        request_id = scope.get("state", {}).get("request_id", request_id_ctx.get())
        message = f"Request body is larger than {self.max_bytes} bytes."
        response = error_response(413, "payload_too_large", message, request_id)
        await response(scope, receive, send)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        declared = _header(scope, b"content-length")
        if declared and declared.isdigit() and int(declared) > self.max_bytes:
            await self._reject(scope, receive, send)
            return
        received = 0
        started = False

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise _BodyTooLarge
            return message

        async def tracked_send(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracked_send)
        except _BodyTooLarge:
            if started:
                raise
            await self._reject(scope, receive, send)
