"""Domain error hierarchy. Framework-free: the API layer maps each `code` to an HTTP response."""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    """Base class for expected, handled errors. `message` is safe to show to a client."""

    code = "internal_error"

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class InvalidInputError(AppError):
    """A request broke a business rule."""

    code = "invalid_input"


class UnauthorizedError(AppError):
    """Missing or wrong API key."""

    code = "unauthorized"


class TicketNotFoundError(AppError):
    """No ticket with that id in the queue."""

    code = "ticket_not_found"


class ReviewNotPendingError(AppError):
    """A review decision arrived for a ticket that is not waiting for review."""

    code = "review_not_pending"


class DataFileError(AppError):
    """A data file is missing or is not the expected JSON document."""

    code = "data_error"


class LLMError(AppError):
    """The model call failed or returned something unusable at the transport level."""

    code = "llm_error"


class LLMTimeoutError(LLMError):
    """The model call timed out."""

    code = "llm_timeout"


class LLMRateLimitError(LLMError):
    """The model endpoint rate-limited the call."""

    code = "llm_rate_limited"


class GraphExecutionError(AppError):
    """The triage graph failed or hit its step limit."""

    code = "graph_error"
