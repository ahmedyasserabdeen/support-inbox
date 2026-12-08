"""Triage service: runs tickets through the graph and builds the review queue from graph state.

Routes and the eval talk to this service; only this layer touches the compiled graph.
"""

from __future__ import annotations

import asyncio
import contextlib
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from langgraph.errors import GraphRecursionError
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command

from config.logger import get_logger
from config.settings import Settings
from src.graph.trace import run_config
from src.services.data import LoadedTicket
from src.utils.exceptions import (
    GraphExecutionError,
    InvalidInputError,
    ReviewNotPendingError,
    TicketNotFoundError,
)
from src.utils.models import (
    FLAG_MALFORMED,
    PRIORITIES,
    ReviewDecision,
    Ticket,
    TicketRecord,
    TriageResult,
)

logger = get_logger(__name__)

PENDING = "pending_review"
TRIAGING = "triaging"
NEW = "new"
FINAL_STATUSES = ("approved", "rejected")
SUBMITTED_ID_PREFIX = "M-"
SUBMITTED_ID_HEX_CHARS = 8
DEFAULT_CHANNEL = "api"
# Queue order: escalated tickets waiting for review first, then the rest of the pending ones,
# then tickets still being triaged, untriaged ones, and finally reviewed ones.
_STATUS_RANK = {PENDING: 1, TRIAGING: 2, NEW: 3, "approved": 4, "rejected": 4}


def _log_task_failure(task: asyncio.Task[Any]) -> None:
    """Background tasks have no caller to raise to: log their failure instead."""
    if task.cancelled():
        logger.info("background task %s cancelled", task.get_name())
    elif task.exception() is not None:
        logger.error("background task %s failed: %r", task.get_name(), task.exception())


def _queue_key(record: TicketRecord) -> tuple[Any, ...]:
    escalated = record.status == PENDING and record.triage is not None and record.triage.escalate
    status_rank = 0 if escalated else _STATUS_RANK[record.status]
    priority_rank = PRIORITIES.index(record.triage.priority) if record.triage else -1
    received = record.ticket.received_at.isoformat() if record.ticket.received_at else ""
    return (status_rank, -priority_rank, received, record.ticket.id)


class TriageService:
    """Starts triage, reads ticket state, builds the queue and resumes threads with decisions."""

    def __init__(
        self, graph: CompiledStateGraph, settings: Settings, tickets: list[LoadedTicket]
    ) -> None:
        self._graph = graph
        self._settings = settings
        self._tickets: dict[str, LoadedTicket] = {item.ticket.id: item for item in tickets}
        self._semaphore = asyncio.Semaphore(settings.LLM_CONCURRENCY)
        self._in_flight: set[str] = set()
        self._review_locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._triage_all_task: asyncio.Task[list[TicketRecord]] | None = None

    @property
    def triage_all_running(self) -> bool:
        """Whether a background triage-all is in progress."""
        return self._triage_all_task is not None and not self._triage_all_task.done()

    async def submit_message(
        self, *, subject: str, body: str, channel: str = "", sender: str = ""
    ) -> TicketRecord:
        """Add a new message to the queue and triage it; it then waits for review like the rest."""
        if not subject.strip() and not body.strip():
            raise InvalidInputError("a message needs a subject or a body")
        ticket = Ticket(
            id=f"{SUBMITTED_ID_PREFIX}{uuid.uuid4().hex[:SUBMITTED_ID_HEX_CHARS]}",
            received_at=datetime.now(timezone.utc),
            channel=channel or DEFAULT_CHANNEL,
            sender=sender,
            subject=subject,
            body=body,
        )
        loaded = LoadedTicket(ticket=ticket)
        self._tickets[ticket.id] = loaded
        logger.info("message %s submitted (%d chars)", ticket.id, len(subject) + len(body))
        return await self.run_ticket(loaded)

    async def restore_submitted(self) -> int:
        """Re-add messages submitted through the API before a restart: their threads live in
        the checkpointer, not in the data file. Returns how many were restored."""
        checkpointer = self._graph.checkpointer
        if not checkpointer:
            return 0
        # Collect the ids first: the SQLite saver holds its lock for the whole listing, so
        # reading a thread's state inside the loop would deadlock.
        thread_ids: list[str] = []
        async for item in checkpointer.alist(None):
            thread_id = item.config["configurable"]["thread_id"]
            if thread_id not in self._tickets and thread_id not in thread_ids:
                thread_ids.append(thread_id)
        restored = 0
        for thread_id in thread_ids:
            snapshot = await self._graph.aget_state(run_config(thread_id, self._settings))
            ticket_data = (snapshot.values or {}).get("ticket")
            if ticket_data:
                ticket = Ticket.model_validate(ticket_data)
                self._tickets[ticket.id] = LoadedTicket(ticket=ticket)
                restored += 1
        return restored

    async def start_triage_all(self) -> tuple[bool, int]:
        """Start triage-all in the background unless one is running.

        Returns (started, number of tickets still waiting for triage).
        """
        queued = len(
            [
                tid
                for tid in self._tickets
                if tid not in self._in_flight and await self._stored_status(tid) == NEW
            ]
        )
        if self.triage_all_running:
            return False, queued
        task = asyncio.create_task(self.triage_all(), name="triage-all")
        task.add_done_callback(_log_task_failure)
        self._triage_all_task = task
        return True, queued

    async def aclose(self) -> None:
        """Stop a running background triage-all (on shutdown)."""
        task = self._triage_all_task
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    @property
    def ticket_ids(self) -> list[str]:
        """Ids of every known ticket, in load order."""
        return list(self._tickets)

    def _loaded(self, ticket_id: str) -> LoadedTicket:
        try:
            return self._tickets[ticket_id]
        except KeyError:
            raise TicketNotFoundError(f"no ticket with id {ticket_id!r}") from None

    async def run_ticket(self, loaded: LoadedTicket) -> TicketRecord:
        """Triage one ticket up to the human_review pause, unless it is already triaged or
        another caller is triaging it right now; then its current record is returned and no
        model call is made."""
        ticket_id = loaded.ticket.id
        # Check and claim with no await in between: a concurrent caller sees the claim.
        if ticket_id in self._in_flight:
            return await self.get_ticket(ticket_id)
        self._in_flight.add(ticket_id)
        try:
            if await self._stored_status(ticket_id) == NEW:
                await self._invoke_graph(loaded)
        finally:
            self._in_flight.discard(ticket_id)
        return await self.get_ticket(ticket_id)

    async def _invoke_graph(self, loaded: LoadedTicket) -> None:
        ticket_id = loaded.ticket.id
        payload = {
            "ticket": loaded.ticket.model_dump(mode="json", by_alias=False),
            "flags": [FLAG_MALFORMED] if loaded.malformed else [],
        }
        async with self._semaphore:
            try:
                await self._graph.ainvoke(payload, config=run_config(ticket_id, self._settings))
            except GraphRecursionError as exc:
                raise GraphExecutionError(f"triage of {ticket_id} hit the step limit") from exc
            except Exception as exc:
                # Boundary: any bug inside a node must not take the queue or the eval down.
                logger.exception("triage graph failed for ticket %s", ticket_id)
                raise GraphExecutionError(f"triage of {ticket_id} failed") from exc

    async def triage_ticket(self, ticket_id: str) -> TicketRecord:
        """Triage one known ticket. A ticket that is already triaged or in progress is returned
        as is, so repeated or concurrent requests make no extra model calls."""
        return await self.run_ticket(self._loaded(ticket_id))

    async def triage_all(self) -> list[TicketRecord]:
        """Triage every ticket that has not been triaged yet (bounded by LLM_CONCURRENCY)."""
        pending = [self._tickets[tid] for tid in self._tickets if (await self._status(tid)) == NEW]
        logger.info("triage-all: %d ticket(s) to triage", len(pending))
        results = await asyncio.gather(
            *(self.run_ticket(item) for item in pending), return_exceptions=True
        )
        records: list[TicketRecord] = []
        for item, result in zip(pending, results, strict=True):
            if isinstance(result, GraphExecutionError):
                logger.error("triage-all: %s", result.message)
                records.append(await self.get_ticket(item.ticket.id))
            elif isinstance(result, BaseException):
                raise result
            else:
                records.append(result)
        return records

    async def _status(self, ticket_id: str) -> str:
        return (await self.get_ticket(ticket_id)).status

    @staticmethod
    def _status_from(values: dict[str, Any]) -> str:
        """Status stored in a thread. A thread never triaged, or a run cut short by a crash or
        restart, counts as new so it can be triaged (again)."""
        stored = values.get("status")
        return stored if stored in (PENDING, *FINAL_STATUSES) else NEW

    async def _stored_status(self, ticket_id: str) -> str:
        snapshot = await self._graph.aget_state(run_config(ticket_id, self._settings))
        return self._status_from(snapshot.values or {})

    async def get_ticket(self, ticket_id: str) -> TicketRecord:
        """Current state of one ticket."""
        loaded = self._loaded(ticket_id)
        snapshot = await self._graph.aget_state(run_config(ticket_id, self._settings))
        values: dict[str, Any] = snapshot.values or {}
        status = TRIAGING if ticket_id in self._in_flight else self._status_from(values)
        ticket = Ticket.model_validate(values["ticket"]) if values.get("ticket") else loaded.ticket
        triage = values.get("triage")
        review = values.get("review")
        return TicketRecord(
            ticket=ticket,
            status=status,
            flags=list(values.get("flags") or []),
            triage=TriageResult.model_validate(triage) if triage else None,
            attempts=values.get("attempts", 0),
            invalid_outputs=values.get("invalid_outputs", 0),
            errors=list(values.get("errors") or []),
            fallback_reason=values.get("fallback_reason"),
            guard_hits=list(values.get("guard_hits") or []),
            guard_ms=values.get("guard_ms", 0.0),
            llm_latency_ms=values.get("llm_latency_ms", 0.0),
            triage_ms=values.get("triage_ms"),
            review=ReviewDecision.model_validate(review) if review else None,
            final_category=values.get("final_category"),
            final_priority=values.get("final_priority"),
            final_reply=values.get("final_reply"),
            reviewed_at=values.get("reviewed_at"),
        )

    async def list_queue(self) -> list[TicketRecord]:
        """All tickets, escalated pending ones first, then by priority and arrival."""
        records = [await self.get_ticket(ticket_id) for ticket_id in self._tickets]
        return sorted(records, key=_queue_key)

    async def submit_review(self, ticket_id: str, decision: ReviewDecision) -> TicketRecord:
        """Resume a ticket paused for review with the reviewer's decision."""
        self._loaded(ticket_id)
        async with self._review_locks[ticket_id]:
            record = await self.get_ticket(ticket_id)
            if record.status != PENDING:
                raise ReviewNotPendingError(
                    f"ticket {ticket_id} is {record.status}, not pending review"
                )
            try:
                await self._graph.ainvoke(
                    Command(resume=decision.model_dump(mode="json")),
                    config=run_config(ticket_id, self._settings),
                )
            except Exception as exc:
                logger.exception("resuming ticket %s failed", ticket_id)
                raise GraphExecutionError(f"recording the review of {ticket_id} failed") from exc
        return await self.get_ticket(ticket_id)
