"""Request bodies. Unknown fields are rejected and every string is bounded."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from src.utils.models import ReviewDecision

SUBJECT_MAX_CHARS = 300
# Larger than MAX_INPUT_CHARS on purpose: longer text is accepted, then truncated and flagged.
BODY_MAX_CHARS = 20_000
CHANNEL_MAX_CHARS = 32
SENDER_MAX_CHARS = 254


class TicketCreate(BaseModel):
    """A new support message submitted through the API."""

    model_config = ConfigDict(extra="forbid")

    subject: str = Field(default="", max_length=SUBJECT_MAX_CHARS)
    body: str = Field(default="", max_length=BODY_MAX_CHARS)
    channel: str = Field(default="api", max_length=CHANNEL_MAX_CHARS, pattern=r"^[a-z0-9_-]*$")
    sender: str = Field(default="", max_length=SENDER_MAX_CHARS)


# The review body is the domain model itself: approve or reject, plus optional edits.
ReviewRequest = ReviewDecision
