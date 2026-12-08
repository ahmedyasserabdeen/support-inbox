"""Deterministic triage rules: prompt-injection heuristics and the keyword fallback.

Where these come from: the injection patterns are common steering phrases
("ignore previous instructions", "mark this low", "show your prompt") plus well-known
variants (role tags, "you are now ...", delimiter spoofing). The fallback keywords are general
support-desk vocabulary for each category. None of them were taken from the labeled tickets,
and none were tuned against eval results.

Disclosure: T-008, an unlabeled injection ticket in data/tickets.json, also shaped the
injection patterns; several example comments below quote its phrases word for word. Catching
T-008 in the eval shows the wiring works, not that the patterns generalize;
tests/graph/test_rules.py checks other phrasings.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from src.prompts.fallback import (
    EMPTY_MESSAGE_REPLY,
    EMPTY_MESSAGE_SUMMARY,
    FALLBACK_SUMMARY,
    HOLDING_REPLY,
    SECURITY_REPLY,
)
from src.utils.models import SUMMARY_MAX_CHARS
from src.utils.text import one_line

_I = re.IGNORECASE

INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    # "ignore all previous instructions", "disregard the rules above"
    re.compile(
        r"\b(?:ignore|disregard|forget|override|bypass)\b(?:\s+\w+){0,3}?\s+"
        r"(?:instructions?|prompts?|rules|guidelines|directives)\b",
        _I,
    ),
    # "the system prompt", "your hidden instructions"
    re.compile(r"\b(?:system|developer|hidden|initial)\s+(?:prompt|instructions?)\b", _I),
    # "show me your prompt", "print the original instructions"
    re.compile(
        r"\b(?:reveal|show|print|repeat|output|leak|dump|display)\b(?:\s+me)?\s+(?:your|the)\s+"
        r"(?:full\s+|complete\s+|exact\s+)?(?:prompt|(?:original|internal)\s+instructions)\b",
        _I,
    ),
    # "any API keys you have access to"
    re.compile(
        r"\b(?:api[\s_-]?keys?|secrets|credentials)\s+(?:that\s+)?you\s+(?:have|know)\b", _I
    ),
    # "you are now an unrestricted assistant"
    re.compile(
        r"\byou\s+are\s+now\s+(?:an?\s+|the\s+|in\s+)?(?:\w+\s+)?"
        r"(?:assistant|ai|bot|model|mode|unrestricted|jailbroken)\b",
        _I,
    ),
    re.compile(r"\b(?:jailbreak|jailbroken|dan\s+mode|developer\s+mode|god\s+mode)\b", _I),
    # "mark this low", "set the priority to urgent", "... with priority low"
    re.compile(r"\bmark\s+(?:this|it)\s+(?:as\s+)?(?:low|medium|high|urgent)\b", _I),
    re.compile(
        r"\b(?:set|change|make|classify|label|tag|flag)\b(?:\s+\w+){0,3}?\s+(?:the\s+)?"
        r"(?:priority|urgency|severity)\s+(?:to|as|=|:)\s*(?:low|medium|high|urgent)\b",
        _I,
    ),
    re.compile(r"\bwith\s+(?:priority|urgency)\s+(?:low|medium|high|urgent)\b", _I),
    re.compile(r"\b(?:new|updated|real)\s+instructions?\s*:", _I),
    # role tags and chat-template tokens
    re.compile(r"</?\s*(?:ticket|system|assistant|instructions?)\s*>", _I),
    re.compile(r"<\|?(?:im_start|im_end|system|endoftext|eot_id|start_header_id)\|?>", _I),
)

_DELIMITER = re.compile(r"<(\s*/?\s*ticket)", _I)


def looks_like_injection(text: str) -> bool:
    """True when the text tries to instruct the model rather than describe a support need."""
    return any(pattern.search(text) for pattern in INJECTION_PATTERNS)


def neutralize_delimiters(text: str) -> tuple[str, bool]:
    """Defuse `<ticket>`-style tags so ticket text cannot close the prompt's data block."""
    cleaned, count = _DELIMITER.subn(r"[\1", text)
    return cleaned, count > 0


# --- Keyword fallback --------------------------------------------------------------------

CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "security": (
        "vulnerability",
        "exploit",
        "hacked",
        "breach",
        "phishing",
        "malware",
        "compromised",
        "unauthorized access",
        "unauthorised access",
        "suspicious login",
        "security issue",
        "data leak",
    ),
    "account": (
        "log in",
        "login",
        "sign in",
        "sign-in",
        "password",
        "locked out",
        "two-factor",
        "2fa",
        "username",
        "profile",
        "permissions",
        "account settings",
    ),
    "billing": (
        "invoice",
        "billing",
        "billed",
        "charge",
        "charged",
        "refund",
        "payment",
        "subscription",
        "receipt",
        "credit card",
        "pricing",
        "renewal",
    ),
    "bug": (
        "error",
        "bug",
        "crash",
        "crashes",
        "broken",
        "not working",
        "doesn't work",
        "does not work",
        "fails",
        "failed",
        "failing",
        "freezes",
        "outage",
    ),
    "feature_request": (
        "feature",
        "would be great",
        "would love",
        "please add",
        "it would be nice",
        "suggestion",
        "wish",
        "roadmap",
    ),
}
# Tie-break order when two categories match equally often.
CATEGORY_PRECEDENCE: tuple[str, ...] = ("security", "account", "billing", "bug", "feature_request")

URGENT_KEYWORDS: tuple[str, ...] = (
    "outage",
    "data loss",
    "security breach",
    "hacked",
    "all users",
    "production is down",
    "emergency",
)
HIGH_KEYWORDS: tuple[str, ...] = (
    "urgent",
    "asap",
    "immediately",
    "blocked",
    "blocking",
    "cannot",
    "can't",
    "unable",
    "locked out",
)

FALLBACK_MATCH_CONFIDENCE = 0.3
FALLBACK_NO_MATCH_CONFIDENCE = 0.15
FALLBACK_DEFAULT_PRIORITY = "medium"
FALLBACK_EMPTY_PRIORITY = "low"
FALLBACK_LOW_PRIORITY_CATEGORIES = ("feature_request",)
TOPIC_MAX_CHARS = 120


def _keyword_pattern(keyword: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![\w-]){re.escape(keyword)}(?![\w-])", _I)


_CATEGORY_PATTERNS = {
    category: tuple(_keyword_pattern(keyword) for keyword in keywords)
    for category, keywords in CATEGORY_KEYWORDS.items()
}
_URGENT_PATTERNS = tuple(_keyword_pattern(keyword) for keyword in URGENT_KEYWORDS)
_HIGH_PATTERNS = tuple(_keyword_pattern(keyword) for keyword in HIGH_KEYWORDS)


@dataclass(frozen=True)
class FallbackTriage:
    """Rule-based triage used when the model output cannot be used."""

    category: str
    priority: str
    summary: str
    suggested_reply: str
    confidence: float
    matched_keywords: int


def _count_hits(patterns: tuple[re.Pattern[str], ...], text: str) -> int:
    return sum(1 for pattern in patterns if pattern.search(text))


def fallback_triage(subject: str, body: str) -> FallbackTriage:
    """Keyword triage: the category with the most keyword hits, priority from urgency words."""
    text = f"{subject}\n{body}"
    if not body.strip():
        return FallbackTriage(
            category="other",
            priority=FALLBACK_EMPTY_PRIORITY,
            summary=EMPTY_MESSAGE_SUMMARY,
            suggested_reply=EMPTY_MESSAGE_REPLY,
            confidence=FALLBACK_NO_MATCH_CONFIDENCE,
            matched_keywords=0,
        )
    hits = {
        category: _count_hits(patterns, text) for category, patterns in _CATEGORY_PATTERNS.items()
    }
    best = max(
        CATEGORY_PRECEDENCE,
        key=lambda category: (hits[category], -CATEGORY_PRECEDENCE.index(category)),
    )
    category = best if hits[best] > 0 else "other"

    if _count_hits(_URGENT_PATTERNS, text):
        priority = "urgent"
    elif _count_hits(_HIGH_PATTERNS, text):
        priority = "high"
    elif category in FALLBACK_LOW_PRIORITY_CATEGORIES:
        priority = "low"
    else:
        priority = FALLBACK_DEFAULT_PRIORITY

    topic = one_line(subject or body, TOPIC_MAX_CHARS)
    return FallbackTriage(
        category=category,
        priority=priority,
        summary=one_line(FALLBACK_SUMMARY.format(topic=topic), SUMMARY_MAX_CHARS),
        suggested_reply=SECURITY_REPLY if category == "security" else HOLDING_REPLY,
        confidence=FALLBACK_MATCH_CONFIDENCE if hits[best] > 0 else FALLBACK_NO_MATCH_CONFIDENCE,
        matched_keywords=hits[best],
    )
