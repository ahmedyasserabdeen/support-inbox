"""Response models returned by the API."""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel

from src.utils.models import Category, Priority, Source, TicketRecord, TicketStatus

# The full ticket view (ticket, triage, review state) is the service's record as is.
TicketDetail = TicketRecord


class HealthResponse(BaseModel):
    """Liveness payload. Built without any external call."""

    status: Literal["ok"]
    service: str
    version: str
    env: str
    uptime_s: float


class ErrorDetail(BaseModel):
    """Safe, generic error description; never contains prompts, keys or stack traces."""

    code: str
    message: str
    request_id: str
    details: list[dict[str, Any]] | dict[str, Any] | None = None


class ErrorResponse(BaseModel):
    """Every error response has this shape."""

    error: ErrorDetail


class QueueItem(BaseModel):
    """One row of the review queue."""

    id: str
    subject: str
    channel: str
    sender: str
    received_at: datetime | None
    status: TicketStatus
    category: Category | None = None
    priority: Priority | None = None
    confidence: float | None = None
    escalate: bool = False
    escalation_reasons: list[str] = []
    source: Source | None = None
    flags: list[str] = []
    summary: str | None = None

    @classmethod
    def from_record(cls, record: TicketRecord) -> QueueItem:
        """Flatten a ticket record into a queue row."""
        triage = record.triage
        return cls(
            id=record.ticket.id,
            subject=record.ticket.subject,
            channel=record.ticket.channel,
            sender=record.ticket.sender,
            received_at=record.ticket.received_at,
            status=record.status,
            category=record.final_category or (triage.category if triage else None),
            priority=record.final_priority or (triage.priority if triage else None),
            confidence=triage.confidence if triage else None,
            escalate=triage.escalate if triage else False,
            escalation_reasons=triage.escalation_reasons if triage else [],
            source=triage.source if triage else None,
            flags=record.flags,
            summary=triage.summary if triage else None,
        )


class QueueResponse(BaseModel):
    """The review queue: escalated tickets waiting for review come first."""

    items: list[QueueItem]
    total: int
    counts: dict[str, int]
    triage_all_running: bool

    @classmethod
    def from_records(
        cls, records: list[TicketRecord], *, triage_all_running: bool
    ) -> QueueResponse:
        """Build the queue payload from records already in queue order."""
        return cls(
            items=[QueueItem.from_record(record) for record in records],
            total=len(records),
            counts=dict(Counter(record.status for record in records)),
            triage_all_running=triage_all_running,
        )


class TriageAllAccepted(BaseModel):
    """Answer to a triage-all request; the work continues in the background."""

    started: bool
    queued: int
    running: bool
