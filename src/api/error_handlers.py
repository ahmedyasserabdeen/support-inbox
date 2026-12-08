"""Map exceptions to the standard error body `{error: {code, message, request_id, details?}}`.

Messages are safe and generic: no prompts, keys, stack traces or provider payloads. Model
misbehaviour never reaches here; it ends in a fallback triage inside the graph.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from config.logger import get_logger, request_id_ctx
from src.utils.exceptions import AppError

logger = get_logger(__name__)

STATUS_BY_CODE = {
    "invalid_input": 400,
    "unauthorized": 401,
    "ticket_not_found": 404,
    "review_not_pending": 409,
    "graph_error": 500,
    "data_error": 500,
}
HTTP_CODES = {404: "not_found", 405: "method_not_allowed", 413: "payload_too_large"}
INTERNAL_ERROR_MESSAGE = "Internal server error."


def current_request_id(request: Request | None = None) -> str:
    """Request id set by the middleware (state first, then the logging context)."""
    if request is not None:
        request_id = getattr(request.state, "request_id", None)
        if request_id:
            return str(request_id)
    return request_id_ctx.get()


def error_response(
    status: int,
    code: str,
    message: str,
    request_id: str,
    details: list[dict[str, Any]] | dict[str, Any] | None = None,
) -> JSONResponse:
    """The standard error body."""
    error: dict[str, Any] = {"code": code, "message": message, "request_id": request_id}
    if details is not None:
        error["details"] = details
    return JSONResponse(status_code=status, content={"error": error})


async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    """Domain errors: status from the error code."""
    status = STATUS_BY_CODE.get(exc.code, 500)
    if status >= 500:
        logger.error("%s: %s", exc.code, exc.message, exc_info=exc.__cause__ or exc)
    else:
        logger.info("%s: %s", exc.code, exc.message)
    return error_response(status, exc.code, exc.message, current_request_id(request))


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """422 with field locations and messages; the submitted values are never echoed."""
    details = [
        {"loc": [str(part) for part in error["loc"]], "msg": error["msg"], "type": error["type"]}
        for error in exc.errors()
    ]
    return error_response(
        422, "validation_error", "Request validation failed.", current_request_id(request), details
    )


async def http_error_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Framework HTTP errors (unknown route, wrong method) in the standard shape."""
    code = HTTP_CODES.get(exc.status_code, "http_error")
    message = exc.detail if isinstance(exc.detail, str) else "HTTP error."
    return error_response(exc.status_code, code, message, current_request_id(request))


def register_error_handlers(app: FastAPI) -> None:
    """Install the handlers. Unexpected exceptions are handled by the request middleware."""
    app.add_exception_handler(AppError, app_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(StarletteHTTPException, http_error_handler)
