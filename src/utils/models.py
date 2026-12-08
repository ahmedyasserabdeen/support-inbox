"""Pydantic v2 models for every JSON boundary: data files, model output and review decisions.

These models are the single source of truth; JSON Schemas are generated from them.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, field_validator

Category = Literal["billing", "bug", "feature_request", "account", "security", "other"]
Priority = Literal["low", "medium", "high", "urgent"]
Source = Literal["llm", "fallback"]
ReviewAction = Literal["approve", "reject"]
TicketStatus = Literal["new", "triaging", "pending_review", "approved", "rejected"]

CATEGORIES: tuple[str, ...] = get_args(Category)
# Ordered from least to most urgent; used for "within one level" agreement.
PRIORITIES: tuple[str, ...] = get_args(Priority)

TICKET_ID_MAX_CHARS = 64
SUMMARY_MAX_CHARS = 200
REPLY_MAX_CHARS = 2000
NOTE_MAX_CHARS = 1000

# Flags explain to the reviewer why a ticket was treated with extra caution.
FLAG_EMPTY = "empty_input"
FLAG_TRUNCATED = "truncated"
FLAG_INJECTION = "injection_suspected"
FLAG_MALFORMED = "malformed_record"


class Ticket(BaseModel):
    """One inbound support message, shaped like a record of data/tickets.json."""

    model_config = ConfigDict(validate_by_name=True, validate_by_alias=True, extra="ignore")

    id: str = Field(min_length=1, max_length=TICKET_ID_MAX_CHARS)
    received_at: datetime | None = None
    channel: str = ""
    sender: str = Field(default="", alias="from")
    subject: str = ""
    body: str = ""


class Label(BaseModel):
    """Ground-truth category and priority for one ticket."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=TICKET_ID_MAX_CHARS)
    category: Category
    priority: Priority


class LabelsFile(BaseModel):
    """data/labels.json. Each label is validated on its own so one bad row cannot drop the rest."""

    model_config = ConfigDict(validate_by_name=True, validate_by_alias=True, extra="ignore")

    readme: str | None = Field(default=None, alias="_README")
    labels: list[dict[str, Any]]


class ModelTriage(BaseModel):
    """The JSON object the model must return: the brief's five triage fields."""

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    category: Category
    priority: Priority
    summary: str = Field(min_length=1, max_length=SUMMARY_MAX_CHARS)
    suggested_reply: str = Field(min_length=1, max_length=REPLY_MAX_CHARS)
    confidence: float = Field(ge=0.0, le=1.0)

    @field_validator("summary")
    @classmethod
    def _summary_is_one_line(cls, value: str) -> str:
        if "\n" in value or "\r" in value:
            raise ValueError("must be a single line")
        return value

    @field_validator("confidence", mode="before")
    @classmethod
    def _confidence_is_not_boolean(cls, value: object) -> object:
        if isinstance(value, bool):
            raise ValueError("must be a number between 0 and 1, not a boolean")
        return value


class TriageResult(ModelTriage):
    """The triage a reviewer sees: model fields plus the policy's decisions."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    escalate: bool
    escalation_reasons: list[str] = Field(default_factory=list)
    source: Source
    flags: list[str] = Field(default_factory=list)


class ReviewDecision(BaseModel):
    """A reviewer's decision. It resumes a ticket paused at the human_review node."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    action: ReviewAction
    edited_reply: str | None = Field(default=None, min_length=1, max_length=REPLY_MAX_CHARS)
    category: Category | None = None
    priority: Priority | None = None
    note: str | None = Field(default=None, max_length=NOTE_MAX_CHARS)


class TicketRecord(BaseModel):
    """A ticket with its triage and review state, as the review queue shows it."""

    ticket: Ticket
    status: TicketStatus
    flags: list[str] = Field(default_factory=list)
    triage: TriageResult | None = None
    attempts: int = 0
    invalid_outputs: int = 0
    errors: list[str] = Field(default_factory=list)
    fallback_reason: str | None = None
    guard_hits: list[str] = Field(default_factory=list)
    guard_ms: float = 0.0
    llm_latency_ms: float = 0.0
    triage_ms: float | None = None
    review: ReviewDecision | None = None
    final_category: Category | None = None
    final_priority: Priority | None = None
    final_reply: str | None = None
    reviewed_at: datetime | None = None


class EvalMetrics(BaseModel):
    """Headline metrics on the labeled subset (exact match)."""

    model_config = ConfigDict(extra="forbid")

    category_accuracy: float = Field(ge=0.0, le=1.0)
    priority_agreement: float = Field(ge=0.0, le=1.0)


class EvalPrediction(BaseModel):
    """One prediction in eval/results.json, exactly the brief's fields."""

    model_config = ConfigDict(extra="forbid")

    id: str
    category: Category
    priority: Priority
    summary: str
    suggested_reply: str
    confidence: float = Field(ge=0.0, le=1.0)
    escalate: bool


class EvalDocument(BaseModel):
    """eval/results.json in the brief's exact shape."""

    model_config = ConfigDict(extra="forbid")

    metrics: EvalMetrics
    predictions: list[EvalPrediction]

    @field_validator("predictions")
    @classmethod
    def _ids_are_unique(cls, predictions: list[EvalPrediction]) -> list[EvalPrediction]:
        ids = [prediction.id for prediction in predictions]
        if len(ids) != len(set(ids)):
            raise ValueError("prediction ids must be unique")
        return predictions
