"""Eval metrics as pure functions."""

from __future__ import annotations

from eval.metrics import (
    category_accuracy,
    confidence_buckets,
    confusion_matrix,
    labeled_pairs,
    percentile,
    priority_agreement,
    priority_within_one,
    ratio,
)
from src.utils.models import EvalPrediction, Label


def _prediction(ticket_id: str, category: str, priority: str, confidence: float) -> EvalPrediction:
    return EvalPrediction(
        id=ticket_id,
        category=category,
        priority=priority,
        summary="s",
        suggested_reply="r",
        confidence=confidence,
        escalate=False,
    )


PREDICTIONS = [
    _prediction("A", "billing", "high", 0.95),
    _prediction("B", "bug", "medium", 0.65),
    _prediction("C", "other", "low", 0.2),
    _prediction("D", "account", "urgent", 1.0),
    _prediction("E", "bug", "high", 0.5),  # unlabeled
]
LABELS = {
    "A": Label(id="A", category="billing", priority="high"),
    "B": Label(id="B", category="bug", priority="high"),
    "C": Label(id="C", category="account", priority="low"),
    "D": Label(id="D", category="account", priority="low"),
}


def test_only_labeled_tickets_are_scored() -> None:
    pairs = labeled_pairs(PREDICTIONS, LABELS)
    assert [p.prediction.id for p in pairs] == ["A", "B", "C", "D"]


def test_exact_and_within_one_agreement() -> None:
    pairs = labeled_pairs(PREDICTIONS, LABELS)
    assert category_accuracy(pairs) == 0.75
    assert priority_agreement(pairs) == 0.5
    assert priority_within_one(pairs) == 0.75


def test_confusion_matrix_rows_are_labels() -> None:
    matrix = confusion_matrix(labeled_pairs(PREDICTIONS, LABELS))
    assert matrix["account"]["other"] == 1
    assert matrix["account"]["account"] == 1
    assert matrix["billing"]["billing"] == 1
    assert sum(sum(row.values()) for row in matrix.values()) == 4


def test_confidence_buckets_include_one_in_the_last_bucket() -> None:
    rows = confidence_buckets(labeled_pairs(PREDICTIONS, LABELS))
    assert [row.count for row in rows] == [1, 0, 1, 2]
    top = rows[-1]
    assert (top.category_correct, top.priority_correct) == (2, 1)


def test_ratio_and_percentile_edge_cases() -> None:
    assert ratio(1, 0) == 0.0
    assert ratio(2, 3) == 0.6667
    assert percentile([], 0.5) == 0.0
    assert percentile([5.0, 1.0, 3.0], 0.5) == 3.0
    assert percentile([5.0, 1.0, 3.0], 0.95) == 5.0
    assert category_accuracy([]) == 0.0
