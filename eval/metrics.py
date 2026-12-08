"""Eval metrics: pure functions over predictions, labels and per-ticket run records."""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field

from src.graph.nodes.fallback import REASON_MODEL_ERROR
from src.utils.models import CATEGORIES, PRIORITIES, EvalPrediction, Label, TicketRecord

RATE_DECIMALS = 4
# Confidence buckets: [low, high) except the last one, which includes 1.0.
CONFIDENCE_BUCKETS: tuple[tuple[float, float], ...] = (
    (0.0, 0.3),
    (0.3, 0.6),
    (0.6, 0.8),
    (0.8, 1.0),
)


@dataclass(frozen=True)
class TicketRun:
    """What happened to one ticket during the eval run."""

    ticket_id: str
    record: TicketRecord | None  # None only if the graph itself failed
    error: str | None
    wall_ms: float


@dataclass(frozen=True)
class LabeledPair:
    """A prediction next to its ground-truth label."""

    prediction: EvalPrediction
    label: Label


@dataclass(frozen=True)
class BucketRow:
    """Accuracy of the labeled tickets whose confidence falls in one bucket."""

    low: float
    high: float
    count: int
    category_correct: int
    priority_correct: int


@dataclass
class RunStats:
    """Counts behind the rates in the report."""

    tickets: int = 0
    escalated: int = 0
    fallback: int = 0
    fallback_reasons: Counter[str] = field(default_factory=Counter)
    retried: int = 0
    model_outputs: int = 0
    invalid_outputs: int = 0
    transport_failures: int = 0
    graph_failures: int = 0
    guard_hits: Counter[str] = field(default_factory=Counter)
    guard_tickets: int = 0
    guard_ms: float = 0.0
    triage_ms: list[float] = field(default_factory=list)


def ratio(numerator: int, denominator: int) -> float:
    """numerator / denominator rounded for reporting; 0.0 when there is nothing to divide."""
    return round(numerator / denominator, RATE_DECIMALS) if denominator else 0.0


def labeled_pairs(predictions: list[EvalPrediction], labels: dict[str, Label]) -> list[LabeledPair]:
    """Predictions that have a label, in prediction order."""
    return [
        LabeledPair(prediction, labels[prediction.id])
        for prediction in predictions
        if prediction.id in labels
    ]


def category_accuracy(pairs: list[LabeledPair]) -> float:
    """Share of labeled tickets whose predicted category equals the label."""
    return ratio(sum(p.prediction.category == p.label.category for p in pairs), len(pairs))


def priority_agreement(pairs: list[LabeledPair]) -> float:
    """Share of labeled tickets whose predicted priority equals the label (exact match)."""
    return ratio(sum(p.prediction.priority == p.label.priority for p in pairs), len(pairs))


def priority_within_one(pairs: list[LabeledPair]) -> float:
    """Share of labeled tickets whose priority is at most one level from the label."""
    close = sum(
        abs(PRIORITIES.index(p.prediction.priority) - PRIORITIES.index(p.label.priority)) <= 1
        for p in pairs
    )
    return ratio(close, len(pairs))


def confusion_matrix(pairs: list[LabeledPair]) -> dict[str, dict[str, int]]:
    """counts[label][prediction] over every category."""
    matrix = {truth: dict.fromkeys(CATEGORIES, 0) for truth in CATEGORIES}
    for pair in pairs:
        matrix[pair.label.category][pair.prediction.category] += 1
    return matrix


def _in_bucket(value: float, low: float, high: float, last: bool) -> bool:
    return low <= value <= high if last else low <= value < high


def confidence_buckets(pairs: list[LabeledPair]) -> list[BucketRow]:
    """Category and priority accuracy per confidence bucket (does confidence mean anything?)."""
    rows = []
    for index, (low, high) in enumerate(CONFIDENCE_BUCKETS):
        last = index == len(CONFIDENCE_BUCKETS) - 1
        members = [p for p in pairs if _in_bucket(p.prediction.confidence, low, high, last)]
        rows.append(
            BucketRow(
                low=low,
                high=high,
                count=len(members),
                category_correct=sum(p.prediction.category == p.label.category for p in members),
                priority_correct=sum(p.prediction.priority == p.label.priority for p in members),
            )
        )
    return rows


def percentile(values: list[float], fraction: float) -> float:
    """Nearest-rank percentile; 0.0 for an empty list."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, math.ceil(fraction * len(ordered)))
    return ordered[rank - 1]


def run_stats(runs: list[TicketRun]) -> RunStats:
    """Aggregate per-ticket outcomes into the counts the report needs."""
    stats = RunStats(tickets=len(runs))
    for run in runs:
        record = run.record
        if record is None or record.triage is None:
            stats.graph_failures += 1
            stats.fallback += 1
            stats.escalated += 1
            stats.fallback_reasons["graph_error"] += 1
            continue
        triage = record.triage
        stats.escalated += triage.escalate
        if triage.source == "fallback":
            stats.fallback += 1
            reason = (record.fallback_reason or "unknown").split(":", 1)[0]
            stats.fallback_reasons[reason] += 1
        # A transport failure ends the model loop, so it happens at most once per ticket.
        model_error = (record.fallback_reason or "").startswith(REASON_MODEL_ERROR)
        calls = record.attempts
        stats.transport_failures += int(model_error)
        stats.model_outputs += calls - int(model_error)
        stats.invalid_outputs += record.invalid_outputs
        stats.retried += calls > 1
        if record.guard_hits:
            stats.guard_tickets += 1
            stats.guard_hits.update(record.guard_hits)
        stats.guard_ms += record.guard_ms
        if record.triage_ms is not None:
            stats.triage_ms.append(record.triage_ms)
    return stats
