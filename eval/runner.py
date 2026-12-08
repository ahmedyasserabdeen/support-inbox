"""Run the eval: the same compiled triage graph with an in-memory checkpointer, every ticket
up to the human_review interrupt (never resumed), then score and write the outputs.

Composition root for the eval process: it wires settings, the LLM service, the graph and the
triage service, just as `src/app.py` does for the API.
"""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from config.logger import get_logger
from config.settings import Settings
from eval.metrics import TicketRun, labeled_pairs, run_stats
from eval.metrics import category_accuracy as compute_category_accuracy
from eval.metrics import priority_agreement as compute_priority_agreement
from eval.report import ReportContext, render_report
from src.graph.builder import build_graph
from src.graph.memory import open_checkpointer
from src.graph.nodes.policy import FALLBACK_MAX_CONFIDENCE
from src.graph.rules import fallback_triage
from src.llm.service import LLMService
from src.prompts.triage import PROMPT_VERSION
from src.prompts.warmup import build_warmup_messages
from src.services.data import LoadedTicket, load_labels, load_tickets
from src.services.triage import TriageService
from src.utils.exceptions import GraphExecutionError
from src.utils.models import EvalDocument, EvalMetrics, EvalPrediction

logger = get_logger(__name__)

RESULTS_FILE = "results.json"
REPORT_FILE = "report.md"
MS_PER_SECOND = 1000


@dataclass(frozen=True)
class EvalOutcome:
    """What a run produced and the exit code `make eval` should return."""

    exit_code: int
    document: EvalDocument
    results_path: Path
    report_path: Path
    model_calls_succeeded: int
    all_fallback: bool


async def _run_one(service: TriageService, item: LoadedTicket) -> TicketRun:
    started = time.perf_counter()
    try:
        record = await service.run_ticket(item)
        error = None
    except GraphExecutionError as exc:
        record, error = None, exc.message
    return TicketRun(
        ticket_id=item.ticket.id,
        record=record,
        error=error,
        wall_ms=(time.perf_counter() - started) * MS_PER_SECOND,
    )


def _prediction(item: LoadedTicket, run: TicketRun) -> EvalPrediction:
    """The triage that paused for review, or the keyword fallback if the graph itself failed."""
    triage = run.record.triage if run.record else None
    if triage is not None:
        return EvalPrediction(
            id=item.ticket.id,
            category=triage.category,
            priority=triage.priority,
            summary=triage.summary,
            suggested_reply=triage.suggested_reply,
            confidence=triage.confidence,
            escalate=triage.escalate,
        )
    fallback = fallback_triage(item.ticket.subject, item.ticket.body)
    return EvalPrediction(
        id=item.ticket.id,
        category=fallback.category,
        priority=fallback.priority,
        summary=fallback.summary,
        suggested_reply=fallback.suggested_reply,
        confidence=min(fallback.confidence, FALLBACK_MAX_CONFIDENCE),
        escalate=True,
    )


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


async def run_eval(settings: Settings, llm: LLMService | None = None) -> EvalOutcome:
    """Triage every ticket with the real model (or an injected one) and write the outputs."""
    run_started = time.perf_counter()
    tickets = load_tickets(settings.resolve_path(settings.TICKETS_PATH))
    labels = load_labels(settings.resolve_path(settings.LABELS_PATH))
    llm = llm or LLMService(settings)
    try:
        warmup = await llm.warm_up(build_warmup_messages(), timeout=settings.EVAL_WARMUP_TIMEOUT)
        tickets_started = time.perf_counter()
        async with open_checkpointer(settings, backend="memory") as checkpointer:
            service = TriageService(build_graph(llm, settings, checkpointer), settings, tickets)
            runs = list(await asyncio.gather(*(_run_one(service, item) for item in tickets)))
        tickets_wall_s = time.perf_counter() - tickets_started
    finally:
        await llm.aclose()

    predictions = [_prediction(item, run) for item, run in zip(tickets, runs, strict=True)]
    pairs = labeled_pairs(predictions, labels.labels)
    document = EvalDocument(
        metrics=EvalMetrics(
            category_accuracy=compute_category_accuracy(pairs),
            priority_agreement=compute_priority_agreement(pairs),
        ),
        predictions=predictions,
    )
    stats = run_stats(runs)
    all_fallback = stats.fallback == stats.tickets
    output_dir = settings.resolve_path(settings.EVAL_OUTPUT_DIR)
    results_path = output_dir / RESULTS_FILE
    report_path = output_dir / REPORT_FILE
    _write(
        results_path,
        json.dumps(document.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n",
    )
    _write(
        report_path,
        render_report(
            ReportContext(
                generated_at=datetime.now(timezone.utc),
                model=settings.LLM_MODEL,
                base_url=settings.LLM_BASE_URL,
                prompt_version=PROMPT_VERSION,
                max_attempts=settings.MAX_LLM_ATTEMPTS,
                request_timeout=settings.REQUEST_TIMEOUT,
                concurrency=settings.LLM_CONCURRENCY,
                json_mode_requested=settings.LLM_JSON_MODE,
                predictions=predictions,
                labels=labels.labels,
                skipped_labels=labels.skipped,
                pairs=pairs,
                runs=runs,
                stats=stats,
                llm=llm.stats,
                warmup=warmup,
                tickets_wall_s=tickets_wall_s,
                total_wall_s=time.perf_counter() - run_started,
                all_fallback=all_fallback,
            )
        ),
    )

    logger.info(
        "eval: %d predictions | model calls %d attempted, %d succeeded, %d failed "
        "(+ warm-up %s) | category_accuracy=%.4f priority_agreement=%.4f | "
        "fallback %d/%d, retried %d/%d | wrote %s and %s",
        len(predictions),
        llm.stats.attempted,
        llm.stats.succeeded,
        llm.stats.failed,
        "ok" if warmup.ok else "failed",
        document.metrics.category_accuracy,
        document.metrics.priority_agreement,
        stats.fallback,
        stats.tickets,
        stats.retried,
        stats.tickets,
        results_path.name,
        report_path.name,
    )
    exit_code = 0
    if llm.stats.succeeded == 0:
        logger.error(
            "no model call succeeded (%d attempted): this is not an eval. Check that "
            "LLM_BASE_URL (%s) serves LLM_MODEL (%s).",
            llm.stats.attempted,
            settings.LLM_BASE_URL,
            settings.LLM_MODEL,
        )
        exit_code = 1
    elif all_fallback:
        logger.warning(
            "WARNING: the model answered %d call(s) but every ticket fell back to the keyword "
            "rules; see %s",
            llm.stats.succeeded,
            report_path.name,
        )
    return EvalOutcome(
        exit_code=exit_code,
        document=document,
        results_path=results_path,
        report_path=report_path,
        model_calls_succeeded=llm.stats.succeeded,
        all_fallback=all_fallback,
    )
