"""Triage service: statuses, queue order, review flow, concurrency and persistence."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from typing import Any

import pytest
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import PrivateAttr

from src.graph.builder import build_graph
from src.graph.memory import open_checkpointer
from src.llm.service import LLMService
from src.services.data import LoadedTicket
from src.services.triage import TriageService
from src.utils.exceptions import ReviewNotPendingError, TicketNotFoundError
from src.utils.models import ReviewDecision, Ticket
from tests.fakes import ScriptedChatModel, triage_json


def _tickets(count: int = 3) -> list[LoadedTicket]:
    return [
        LoadedTicket(
            Ticket(
                id=f"T-{i}",
                subject=f"Subject {i}",
                body=f"Message number {i}",
                received_at=f"2026-06-22T0{i}:00:00Z",
            )
        )
        for i in range(1, count + 1)
    ]


@asynccontextmanager
async def _service(
    settings, script: list[Any], tickets: list[LoadedTicket] | None = None, backend: str = "memory"
) -> AsyncIterator[tuple[TriageService, ScriptedChatModel]]:
    model = ScriptedChatModel(script=script)
    llm = LLMService(settings, model=model)
    async with open_checkpointer(settings, backend=backend) as checkpointer:
        yield (
            TriageService(
                build_graph(llm, settings, checkpointer), settings, tickets or _tickets()
            ),
            model,
        )


async def test_tickets_start_new_and_booting_makes_no_model_calls(settings) -> None:
    async with _service(settings, []) as (service, model):
        queue = await service.list_queue()
    assert [r.status for r in queue] == ["new", "new", "new"]
    assert model.calls == []


async def test_triage_ticket_is_idempotent(settings) -> None:
    async with _service(settings, [triage_json()]) as (service, model):
        first = await service.triage_ticket("T-1")
        second = await service.triage_ticket("T-1")
    assert first.status == second.status == "pending_review"
    assert len(model.calls) == 1


async def test_unknown_ticket_raises_not_found(settings) -> None:
    async with _service(settings, []) as (service, _):
        with pytest.raises(TicketNotFoundError):
            await service.get_ticket("nope")
        with pytest.raises(TicketNotFoundError):
            await service.submit_review("nope", ReviewDecision(action="approve"))


async def test_queue_puts_escalated_pending_tickets_first(settings) -> None:
    script = [
        triage_json(priority="low", confidence=0.9),
        triage_json(priority="urgent", confidence=0.9),
        triage_json(priority="medium", confidence=0.2),
    ]
    async with _service(settings, script, backend="memory") as (service, _):
        for ticket_id in ("T-1", "T-2", "T-3"):
            await service.triage_ticket(ticket_id)
        queue = await service.list_queue()
    assert [r.ticket.id for r in queue] == ["T-3", "T-2", "T-1"]
    assert queue[0].triage.escalate and queue[0].triage.escalation_reasons == ["low_confidence"]


async def test_review_flow_approve_reject_and_not_pending(settings) -> None:
    async with _service(settings, [triage_json(), triage_json()]) as (service, _):
        with pytest.raises(ReviewNotPendingError):
            await service.submit_review("T-1", ReviewDecision(action="approve"))
        await service.triage_ticket("T-1")
        await service.triage_ticket("T-2")
        approved = await service.submit_review(
            "T-1", ReviewDecision(action="approve", edited_reply="Edited.", category="account")
        )
        rejected = await service.submit_review("T-2", ReviewDecision(action="reject", note="spam"))
        with pytest.raises(ReviewNotPendingError):
            await service.submit_review("T-1", ReviewDecision(action="reject"))
    assert approved.status == "approved"
    assert approved.final_reply == "Edited."
    assert approved.final_category == "account"
    assert approved.review.edited_reply == "Edited."
    assert rejected.status == "rejected" and rejected.final_reply is None
    assert rejected.review.note == "spam"


async def test_approve_without_edit_keeps_the_suggested_reply(settings) -> None:
    async with _service(settings, [triage_json()]) as (service, _):
        record = await service.triage_ticket("T-1")
        approved = await service.submit_review("T-1", ReviewDecision(action="approve"))
    assert approved.final_reply == record.triage.suggested_reply


class _ConcurrencyProbe(ScriptedChatModel):
    """Async fake that records how many calls overlap.

    Calls wait (up to `max_wait_s`) until `overlap_target` calls have been in flight at once, so
    whether calls overlap does not depend on how fast the checkpointer is.
    """

    active: int = 0
    peak: int = 0
    overlap_target: int = 1
    max_wait_s: float = 0.5
    _overlapped: asyncio.Event | None = PrivateAttr(default=None)

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        self.active += 1
        self.peak = max(self.peak, self.active)
        if self._overlapped is None:
            self._overlapped = asyncio.Event()
        if self.active >= self.overlap_target:
            self._overlapped.set()
        with suppress(asyncio.TimeoutError):
            await asyncio.wait_for(self._overlapped.wait(), self.max_wait_s)
        await asyncio.sleep(0.02)
        self.active -= 1
        self.calls.append({"messages": messages, "kwargs": kwargs})
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=triage_json()))])


async def test_concurrent_triage_of_one_ticket_calls_the_model_once(settings) -> None:
    probe = _ConcurrencyProbe()
    llm = LLMService(settings, model=probe)
    async with open_checkpointer(settings, backend="memory") as checkpointer:
        service = TriageService(build_graph(llm, settings, checkpointer), settings, _tickets(1))
        first, second = await asyncio.gather(
            service.triage_ticket("T-1"), service.triage_ticket("T-1")
        )
        final = await service.get_ticket("T-1")
    assert len(probe.calls) == 1
    assert first.status == "pending_review"
    assert second.status in ("triaging", "pending_review")
    assert final.status == "pending_review" and final.attempts == 1


@pytest.mark.parametrize("backend", ["memory", "sqlite"])
async def test_triage_all_respects_the_concurrency_limit(make_settings, backend: str) -> None:
    settings = make_settings(LLM_CONCURRENCY=2)
    probe = _ConcurrencyProbe(overlap_target=2)
    llm = LLMService(settings, model=probe)
    async with open_checkpointer(settings, backend=backend) as checkpointer:
        service = TriageService(build_graph(llm, settings, checkpointer), settings, _tickets(6))
        records = await service.triage_all()
        again = await service.triage_all()
    assert len(records) == 6 and all(r.status == "pending_review" for r in records)
    assert again == []
    assert probe.peak == 2
    assert len(probe.calls) == 6


async def test_review_state_survives_a_restart(settings) -> None:
    tickets = _tickets(1)
    async with _service(settings, [triage_json()], tickets, backend="sqlite") as (service, _):
        triaged = await service.triage_ticket("T-1")
    # "Restart": new checkpointer connection, new graph, new service, a model with no answers.
    async with _service(settings, [], tickets, backend="sqlite") as (service, model):
        restored = await service.get_ticket("T-1")
        assert restored.status == "pending_review"
        assert restored.triage == triaged.triage
        await service.submit_review("T-1", ReviewDecision(action="approve", edited_reply="Final."))
        assert model.calls == []
    async with _service(settings, [], tickets, backend="sqlite") as (service, _):
        final = await service.get_ticket("T-1")
    assert final.status == "approved" and final.final_reply == "Final."
