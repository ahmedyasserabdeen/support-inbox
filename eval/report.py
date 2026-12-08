"""Render eval/report.md: metrics, rates, latency and per-ticket notes from one run."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlparse

from eval.metrics import (
    LabeledPair,
    RunStats,
    TicketRun,
    category_accuracy,
    confidence_buckets,
    confusion_matrix,
    percentile,
    priority_agreement,
    priority_within_one,
    ratio,
)
from src.llm.service import LLMCallStats, WarmupResult
from src.utils.models import CATEGORIES, EvalPrediction, Label, TicketRecord, TriageResult

P50 = 0.5
P95 = 0.95
MS_PER_SECOND = 1000


@dataclass(frozen=True)
class ReportContext:
    """Everything the report shows about one run."""

    generated_at: datetime
    model: str
    base_url: str
    prompt_version: str
    max_attempts: int
    request_timeout: float
    concurrency: int
    json_mode_requested: bool
    predictions: list[EvalPrediction]
    labels: dict[str, Label]
    skipped_labels: list[str]
    pairs: list[LabeledPair]
    runs: list[TicketRun]
    stats: RunStats
    llm: LLMCallStats
    warmup: WarmupResult
    tickets_wall_s: float
    total_wall_s: float
    all_fallback: bool


def _pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def _count(part: int, whole: int) -> str:
    return f"{part}/{whole} ({_pct(ratio(part, whole))})"


def _host(base_url: str) -> str:
    parsed = urlparse(base_url)
    return parsed.netloc or base_url


def _latency_row(name: str, values: list[float]) -> str:
    if not values:
        return f"| {name} | - | - | - | - | 0 |"
    mean = sum(values) / len(values)
    return (
        f"| {name} | {mean:.0f} | {percentile(values, P50):.0f} | "
        f"{percentile(values, P95):.0f} | {max(values):.0f} | {len(values)} |"
    )


def _headline(ctx: ReportContext) -> list[str]:
    n = len(ctx.pairs)
    cat_ok = sum(p.prediction.category == p.label.category for p in ctx.pairs)
    pri_ok = sum(p.prediction.priority == p.label.priority for p in ctx.pairs)
    stats = ctx.stats
    reasons = ", ".join(f"{k}: {v}" for k, v in sorted(stats.fallback_reasons.items())) or "none"
    warmup = (
        f"ok in {ctx.warmup.latency_ms / MS_PER_SECOND:.1f} s"
        if ctx.warmup.ok
        else f"failed after {ctx.warmup.latency_ms / MS_PER_SECOND:.1f} s ({ctx.warmup.error})"
    )
    json_mode = "on" if ctx.json_mode_requested and not ctx.llm.json_mode_disabled else "off"
    if ctx.llm.json_mode_disabled:
        json_mode = "turned off after the endpoint rejected it (HTTP 400)"
    return [
        "## Headline",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| category_accuracy (exact, labeled subset) | {category_accuracy(ctx.pairs):.4f} "
        f"({cat_ok}/{n}) |",
        f"| priority_agreement (exact, labeled subset) | {priority_agreement(ctx.pairs):.4f} "
        f"({pri_ok}/{n}) |",
        f"| priority within one level | {priority_within_one(ctx.pairs):.4f} |",
        f"| escalation rate (all tickets) | {_count(stats.escalated, stats.tickets)} |",
        f"| fallback rate | {_count(stats.fallback, stats.tickets)}; by reason: {reasons} |",
        f"| retry rate (tickets needing more than one call) | "
        f"{_count(stats.retried, stats.tickets)} |",
        f"| invalid-output rate (invalid outputs / model outputs) | "
        f"{_count(stats.invalid_outputs, stats.model_outputs)} |",
        f"| model calls (prediction calls) | {ctx.llm.attempted} attempted, {ctx.llm.succeeded} "
        f"succeeded, {ctx.llm.failed} failed |",
        f"| warm-up call (not a prediction call) | {warmup} |",
        f"| tokens (prediction calls) | {ctx.llm.input_tokens} in, {ctx.llm.output_tokens} out |",
        f"| JSON mode | {json_mode} |",
        "",
    ]


def _latency(ctx: ReportContext) -> list[str]:
    return [
        "## Latency and wall-clock",
        "",
        "| Timing (ms) | mean | p50 | p95 | max | n |",
        "| --- | --- | --- | --- | --- | --- |",
        _latency_row("model call", ctx.llm.latencies_ms),
        _latency_row("ticket triage (ingest to policy)", ctx.stats.triage_ms),
        "",
        f"Wall-clock: warm-up {ctx.warmup.latency_ms / MS_PER_SECOND:.1f} s, "
        f"{ctx.stats.tickets} tickets {ctx.tickets_wall_s:.1f} s at concurrency "
        f"{ctx.concurrency}, whole run {ctx.total_wall_s:.1f} s.",
        "",
    ]


def _guard(ctx: ReportContext) -> list[str]:
    stats = ctx.stats
    lines = [
        "## Reply guard",
        "",
        f"Hits: {sum(stats.guard_hits.values())} on {stats.guard_tickets} ticket(s). "
        f"Guard time: {stats.guard_ms:.2f} ms in total over the run "
        f"({stats.guard_ms / max(stats.tickets, 1):.3f} ms per ticket).",
        "",
    ]
    if stats.guard_hits:
        lines += ["| Rule | Hits |", "| --- | --- |"]
        lines += [f"| {rule} | {count} |" for rule, count in stats.guard_hits.most_common()]
        lines.append("")
    return lines


def _confusion(ctx: ReportContext) -> list[str]:
    matrix = confusion_matrix(ctx.pairs)
    short = {c: c.replace("feature_request", "feature") for c in CATEGORIES}
    lines = [
        "## Category confusion matrix (labeled subset)",
        "",
        "Rows are labels, columns are predictions.",
        "",
        "| label \\ predicted | " + " | ".join(short[c] for c in CATEGORIES) + " |",
        "| --- | " + " | ".join("---" for _ in CATEGORIES) + " |",
    ]
    for truth in CATEGORIES:
        lines.append(
            f"| {short[truth]} | " + " | ".join(str(matrix[truth][p]) for p in CATEGORIES) + " |"
        )
    lines.append("")
    return lines


def _buckets(ctx: ReportContext) -> list[str]:
    lines = [
        "## Accuracy by confidence bucket (labeled subset)",
        "",
        "Final confidence after the policy's penalties.",
        "",
        "| Confidence | n | category accuracy | priority agreement |",
        "| --- | --- | --- | --- |",
    ]
    for row in confidence_buckets(ctx.pairs):
        closing = "]" if row.high >= 1.0 else ")"
        if row.count:
            cat = f"{_pct(ratio(row.category_correct, row.count))} ({row.category_correct})"
            pri = f"{_pct(ratio(row.priority_correct, row.count))} ({row.priority_correct})"
        else:
            cat = pri = "-"
        lines.append(f"| [{row.low:.1f}, {row.high:.1f}{closing} | {row.count} | {cat} | {pri} |")
    lines.append("")
    return lines


def _ticket_notes(
    record: TicketRecord | None, triage: TriageResult | None, graph_error: str | None
) -> str:
    """Escalation reasons, fallback reason, guard hits and per-attempt errors (no ticket text)."""
    if triage is None:
        return f"graph_error: {graph_error}" if graph_error else "graph_error"
    parts: list[str] = []
    if triage.escalation_reasons:
        parts.append("escalated: " + ", ".join(triage.escalation_reasons))
    if record and record.fallback_reason:
        parts.append(f"fallback: {record.fallback_reason}")
    if record and record.guard_hits:
        parts.append("guard: " + ", ".join(record.guard_hits))
    if record and record.errors:
        parts.extend(record.errors)
    return "; ".join(parts).replace("|", "/") or "-"


def _per_ticket(ctx: ReportContext) -> list[str]:
    lines = [
        "## Per-ticket results",
        "",
        "| id | label | prediction | conf | esc | source | calls | flags | notes |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    runs = {run.ticket_id: run for run in ctx.runs}
    for prediction in ctx.predictions:
        label = ctx.labels.get(prediction.id)
        label_text = f"{label.category}/{label.priority}" if label else "-"
        run = runs.get(prediction.id)
        record = run.record if run else None
        triage = record.triage if record else None
        source = triage.source if triage else "fallback"
        calls = record.attempts if record else 0
        flags = ", ".join(record.flags) if record and record.flags else "-"
        notes = _ticket_notes(record, triage, run.error if run else None)
        lines.append(
            f"| {prediction.id} | {label_text} | {prediction.category}/{prediction.priority} | "
            f"{prediction.confidence:.2f} | {'yes' if prediction.escalate else 'no'} | {source} | "
            f"{calls} | {flags} | {notes} |"
        )
    lines.append("")
    return lines


def render_report(ctx: ReportContext) -> str:
    """The full markdown report."""
    lines = [
        "# Eval report",
        "",
        f"Generated by `make eval` at {ctx.generated_at.isoformat(timespec='seconds')} with model "
        f"`{ctx.model}` at `{_host(ctx.base_url)}`, prompt `{ctx.prompt_version}`, "
        f"up to {ctx.max_attempts} calls per ticket, {ctx.request_timeout:.0f} s timeout per call.",
        f"{len(ctx.predictions)} predictions; metrics use the {len(ctx.pairs)} labeled tickets.",
        "",
    ]
    if ctx.all_fallback:
        lines += [
            "> **WARNING: every ticket fell back to the rule-based triage.** The model answered "
            f"{ctx.llm.succeeded} call(s) but no output passed validation, so these numbers "
            "measure the keyword fallback, not the model.",
            "",
        ]
    if ctx.skipped_labels:
        lines += [f"> Skipped labels: {'; '.join(ctx.skipped_labels)}", ""]
    for section in (_headline, _latency, _guard, _confusion, _buckets, _per_ticket):
        lines += section(ctx)
    return "\n".join(lines).rstrip() + "\n"
