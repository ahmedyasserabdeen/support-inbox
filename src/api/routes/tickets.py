"""Review-queue routes: list, read, submit, triage (one or all) and review tickets.

Routes only parse, call the triage service and return; they never touch the graph.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, status

from src.api.deps import get_triage_service
from src.api.schemas.requests import ReviewRequest, TicketCreate
from src.api.schemas.responses import (
    ErrorResponse,
    QueueResponse,
    TicketDetail,
    TriageAllAccepted,
)
from src.services.triage import TriageService
from src.utils.models import TICKET_ID_MAX_CHARS

router = APIRouter(prefix="/tickets", tags=["tickets"])

Service = Annotated[TriageService, Depends(get_triage_service)]
TicketId = Annotated[str, Path(min_length=1, max_length=TICKET_ID_MAX_CHARS)]

_ERRORS: dict[int | str, dict[str, Any]] = {
    422: {"model": ErrorResponse, "description": "Validation error"},
    500: {"model": ErrorResponse, "description": "Internal or graph error"},
}
_NOT_FOUND: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorResponse, "description": "Ticket not found"}
}


@router.get("", response_model=QueueResponse, summary="Review queue")
async def list_queue(service: Service) -> QueueResponse:
    """All tickets: escalated ones waiting for review first, then by priority and arrival."""
    records = await service.list_queue()
    return QueueResponse.from_records(records, triage_all_running=service.triage_all_running)


@router.post(
    "",
    response_model=TicketDetail,
    response_model_by_alias=False,
    status_code=status.HTTP_201_CREATED,
    summary="Submit and triage a new message",
    responses={400: {"model": ErrorResponse, "description": "Empty message"}, **_ERRORS},
)
async def submit_message(payload: TicketCreate, service: Service) -> TicketDetail:
    """Add a message to the queue and triage it. It then waits for review; nothing is sent."""
    return await service.submit_message(**payload.model_dump())


@router.post(
    "/triage-all",
    response_model=TriageAllAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Triage every untriaged ticket in the background",
)
async def triage_all(service: Service) -> TriageAllAccepted:
    """Start triage-all; poll the queue for progress."""
    started, queued = await service.start_triage_all()
    return TriageAllAccepted(started=started, queued=queued, running=service.triage_all_running)


@router.get(
    "/{ticket_id}",
    response_model=TicketDetail,
    response_model_by_alias=False,
    summary="One ticket with its triage and review state",
    responses={**_NOT_FOUND, **_ERRORS},
)
async def get_ticket(ticket_id: TicketId, service: Service) -> TicketDetail:
    """Ticket text, triage (with flags, reasons, source and errors) and review state."""
    return await service.get_ticket(ticket_id)


@router.post(
    "/{ticket_id}/triage",
    response_model=TicketDetail,
    response_model_by_alias=False,
    summary="Triage one ticket",
    responses={**_NOT_FOUND, **_ERRORS},
)
async def triage_ticket(ticket_id: TicketId, service: Service) -> TicketDetail:
    """Run the triage graph up to human review. Already triaged tickets are returned as is."""
    return await service.triage_ticket(ticket_id)


@router.post(
    "/{ticket_id}/review",
    response_model=TicketDetail,
    response_model_by_alias=False,
    summary="Approve or reject a triaged ticket",
    responses={
        **_NOT_FOUND,
        409: {"model": ErrorResponse, "description": "Ticket is not pending review"},
        **_ERRORS,
    },
)
async def review_ticket(
    ticket_id: TicketId, decision: ReviewRequest, service: Service
) -> TicketDetail:
    """Record the reviewer's decision (optionally with an edited reply and overrides).
    The final reply is stored, never sent."""
    return await service.submit_review(ticket_id, decision)
