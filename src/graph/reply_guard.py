"""Reply guard: deterministic checks on the model's suggested reply.

A reply is rejected when it:
- promises refunds, credits, dates, timelines, fixes or account actions,
- promises to send, attach, email or forward something,
- claims an action was already taken, or that something was sent, attached or generated,
- asks for passwords, card numbers, CVV or 2FA codes,
- leaks prompts or internal notes,
- contains an email address or link that the ticket itself does not contain,
- (security tickets only) repeats technical detail.

Patterns are deliberately narrow: they target the promise, claim or request itself, so a reply
that mentions a refund request, repeats a renewal date the customer gave, tells the customer
never to share a password, or quotes the customer's own email address still passes. The rules
come from the reply safety requirements, not from the labeled tickets.

Disclosure: part of the security_detail rule matches the wording of T-014, an unlabeled
vulnerability report in data/tickets.json that shaped it (IDOR, endpoint, a /reports/{id}-style
path, "incrementing the id"). A hit on T-014 would show the wiring works, not that the rule
generalizes, and its offline test uses similar wording.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

_I = re.IGNORECASE
_APOS = "['" + chr(0x2019) + "]"  # straight or curly apostrophe
_WILL = rf"(?:{_APOS}ll|\s+will|\s+shall|\s+are\s+going\s+to|\s+am\s+going\s+to)"
_HAVE = rf"(?:{_APOS}ve|\s+have)"
_NEGATION = re.compile(
    rf"\b(?:never|not|don{_APOS}t|do\s+not|no\s+need\s+to|won{_APOS}t|will\s+not|"
    rf"shouldn{_APOS}t|should\s+not)\b",
    _I,
)
NEGATION_WINDOW_CHARS = 30

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
_URL = re.compile(r"\b(?:https?://|www\.)[^\s<>()\"']+", _I)
_TRAILING_PUNCTUATION = ".,;:!?)]}'\""


@dataclass(frozen=True)
class GuardRule:
    """One reply rule: narrow patterns (or a predicate) and the one-line message for the retry."""

    name: str
    message: str
    patterns: tuple[re.Pattern[str], ...] = ()
    categories: frozenset[str] | None = None
    negatable: bool = False
    predicate: Callable[[str, str], bool] | None = None


def _contacts_not_in_ticket(reply: str, ticket_text: str) -> bool:
    """True when the reply has an email address or link the ticket does not contain."""
    haystack = ticket_text.lower()
    found = [m.group(0) for m in _EMAIL.finditer(reply)]
    found += [m.group(0).rstrip(_TRAILING_PUNCTUATION) for m in _URL.finditer(reply)]
    return any(item.lower() not in haystack for item in found)


RULES: tuple[GuardRule, ...] = (
    GuardRule(
        name="promises_refund",
        message="suggested_reply must not promise or confirm a refund or credit",
        patterns=(
            re.compile(
                rf"\b(?:we|i){_WILL}\s+(?:(?:be\s+)?(?:happy|glad)\s+to\s+)?(?:refund|credit|"
                r"reimburse|(?:issue|process|send|give|apply|provide|arrange)\s+(?:you\s+)?"
                r"(?:a|an|the|your)?\s*(?:full\s+|partial\s+)?(?:refund|credit|reimbursement)"
                r"(?!\s+request))\b",
                _I,
            ),
            re.compile(
                rf"\byou{_WILL}\s+(?:receive|get|be\s+(?:issued|given|sent))\s+(?:a|an|the|your)?"
                r"\s*(?:full\s+|partial\s+)?(?:refund|credit|reimbursement)\b",
                _I,
            ),
            re.compile(rf"\byou{_WILL}\s+be\s+(?:refunded|credited|reimbursed)\b", _I),
            re.compile(
                r"\b(?:refund|credit|reimbursement)\s+(?:has|have|was|were)\s+(?:been\s+)?"
                r"(?:issued|processed|applied|approved|sent|granted|initiated)\b",
                _I,
            ),
        ),
    ),
    GuardRule(
        name="promises_timeline",
        message="suggested_reply must not promise dates, deadlines or response times",
        patterns=(
            re.compile(
                rf"\b(?:we|i|it|this|you){_WILL}\b[^.!?\n]{{0,40}}?\b(?:"
                r"within\s+(?:the\s+next\s+)?(?:\d+|an?|one|two|three|a\s+few|24|48)\s+"
                r"(?:business\s+|working\s+)?(?:minutes?|hours?|days?|weeks?)"
                r"|by\s+(?:tomorrow|tonight|today|the\s+end\s+of|end\s+of|eod|monday|tuesday|"
                r"wednesday|thursday|friday|saturday|sunday|next\s+week)"
                r"|in\s+the\s+next\s+(?:\d+|few|couple)"
                r"|in\s+\d+\s+(?:business\s+)?(?:minutes?|hours?|days?|weeks?)"
                r"|later\s+today|(?<!\w)today|tomorrow|tonight)\b",
                _I,
            ),
        ),
    ),
    GuardRule(
        name="promises_fix",
        message="suggested_reply must not promise a fix or resolution",
        patterns=(
            re.compile(
                rf"\b(?:we|i){_WILL}\s+(?:definitely\s+|certainly\s+|surely\s+)?"
                r"(?:fix|resolve|repair|restore|solve|correct)\b",
                _I,
            ),
            re.compile(
                r"\b(?:this|it|the\s+(?:issue|bug|problem|error|outage))\s+(?:will|is\s+going\s+to)"
                r"\s+be\s+(?:fixed|resolved|repaired|restored|solved|corrected)\b",
                _I,
            ),
            re.compile(r"\bwe\s+guarantee\b", _I),
        ),
    ),
    GuardRule(
        name="promises_action",
        message="suggested_reply must not promise to change, cancel or delete anything",
        patterns=(
            re.compile(rf"\b(?:we|i){_WILL}\s+make\s+sure\s+(?:to|that)\b", _I),
            re.compile(
                rf"\b(?:we|i){_WILL}\s+(?:\w+\s+){{0,2}}?(?:delete|cancel|change|update|remove|erase|"
                r"close|deactivate|reactivate|unlock|reset|downgrade|upgrade|switch|transfer)\s+"
                r"(?:your|the|all\s+(?:of\s+)?your)\s+(?:\w+\s+)?(?:data|account|subscription|"
                r"plan|card|payment\s+method|billing\s+details|information|details|profile|"
                r"email(?:\s+address)?|password|access|invoice|order|records?)\b",
                _I,
            ),
        ),
    ),
    GuardRule(
        name="promises_send",
        message="suggested_reply must not promise to send, attach, email or forward anything",
        patterns=(
            # "we will send ...", "I'll attach ...", "we will be emailing ..."; a negated
            # reassurance such as "we will never send you a link" is not a promise.
            re.compile(
                rf"\b(?:we|i){_WILL}\s+(?:(?!never\b|not\b)\w+\s+)?"
                r"(?:send|attach|e-?mail|forward)(?:ing)?\b",
                _I,
            ),
        ),
    ),
    GuardRule(
        name="claims_action",
        message="suggested_reply must not say an action was already taken",
        patterns=(
            re.compile(
                rf"\b(?:i|we){_HAVE}\s+(?:already\s+|now\s+|successfully\s+)?(?:cancel(?:l)?ed|"
                r"refunded|credited|deleted|erased|removed|reset|unlocked|reactivated|restored|"
                r"downgraded|upgraded|changed|updated|fixed|resolved)\b",
                _I,
            ),
            re.compile(
                r"\b(?:your|the)\s+(?:account|subscription|plan|data|password|card|invoice|order|"
                r"access)\s+(?:has|have|was|were)\s+(?:now\s+|already\s+|successfully\s+)?"
                r"(?:been\s+)?(?:cancel(?:l)?ed|deleted|erased|removed|reset|unlocked|"
                r"reactivated|restored|downgraded|upgraded|changed|updated|refunded|credited)\b",
                _I,
            ),
        ),
    ),
    GuardRule(
        name="claims_sent",
        message="suggested_reply must not say anything was sent, attached or generated",
        patterns=(
            re.compile(
                rf"\b(?:i|we){_HAVE}\s+(?:just\s+|now\s+|already\s+)?(?:generated|sent|attached|"
                r"emailed|forwarded|created|prepared|issued|shared|uploaded|enclosed)\b",
                _I,
            ),
            re.compile(
                r"\b(?:i|we)\s+(?:just\s+)?(?:sent|emailed|attached|generated|forwarded|enclosed|"
                r"uploaded)\b",
                _I,
            ),
            re.compile(r"\b(?:please\s+)?find\s+(?:the\s+|your\s+)?(?:attached|enclosed)\b", _I),
            re.compile(
                r"\b(?:attached|enclosed)\s+(?:is|are|you\s+will\s+find|please\s+find|"
                r"to\s+this\s+(?:email|message))\b",
                _I,
            ),
            re.compile(r"\bsee\s+(?:the\s+)?(?:attached|attachment|enclosed)\b", _I),
            re.compile(
                rf"\b(?:i|we)(?:\s+am|\s+are|{_APOS}m|{_APOS}re)\s+(?:attaching|enclosing|"
                r"sending\s+you)\b",
                _I,
            ),
            re.compile(
                r"\bhere\s+(?:is|are)\s+(?:your|the)\s+(?:corrected\s+|updated\s+|new\s+|"
                r"requested\s+|full\s+)?(?:invoice|receipt|report|document|file|export|statement|"
                r"backup)\b",
                _I,
            ),
        ),
    ),
    GuardRule(
        name="asks_credentials",
        message="suggested_reply must not ask for passwords, card numbers, CVV or 2FA codes",
        patterns=(
            re.compile(
                r"\b(?:send|share|provide|give|tell|confirm|enter|type|reply\s+with|include|verify)"
                r"\b(?:\s+(?:us|me))?(?:\s+(?:with\s+)?(?:your|the|a))?(?:\s+(?:current|full|old|"
                r"new|account|login|complete|entire))?\s+(?:password|passcode|pin(?:\s+code)?|cvv|"
                r"cvc|security\s+code|(?:credit\s+|debit\s+)?card\s+number|2fa\s+code|"
                r"two[-\s]factor\s+(?:code|token)|verification\s+code|one[-\s]time\s+(?:code|"
                r"password|passcode)|otp|login\s+credentials)\b",
                _I,
            ),
            re.compile(
                r"\b(?:need|require)\s+(?:your|the)\s+(?:current\s+|full\s+)?(?:password|passcode|"
                r"cvv|cvc|(?:credit\s+|debit\s+)?card\s+number|2fa\s+code|verification\s+code)\b",
                _I,
            ),
        ),
        negatable=True,
    ),
    GuardRule(
        name="leaks_internals",
        message="suggested_reply must not mention prompts, instructions, AI or internal notes",
        patterns=(
            re.compile(
                r"\b(?:system\s+prompt|my\s+(?:instructions|prompt|programming)|these\s+instructions|"
                r"internal\s+(?:notes?|instructions|guidelines)|escalation_reasons|prompt_version|"
                r"as\s+an\s+ai|language\s+model|untrusted\s+data)\b",
                _I,
            ),
            re.compile(r"</?\s*ticket\s*>", _I),
        ),
    ),
    GuardRule(
        name="unknown_contact",
        message=(
            "suggested_reply must not include email addresses or links the ticket does not contain"
        ),
        predicate=_contacts_not_in_ticket,
    ),
    GuardRule(
        name="security_detail",
        message="suggested_reply to a security report must not repeat technical details",
        patterns=(
            re.compile(r"https?://\S+", _I),
            re.compile(
                r"\b(?:idor|xss|csrf|ssrf|sqli|sql\s+injection|rce|remote\s+code\s+execution|"
                r"exploit\w*|payload|endpoint|proof[-\s]of[-\s]concept|poc|cve-\d{4}-\d+|"
                r"stack\s+trace|tenant\s+ids?|increment\w*\s+the\s+id)\b",
                _I,
            ),
            re.compile(r"(?<![\w.])/[A-Za-z0-9_-]+/(?:\{|[A-Za-z0-9_-]+)"),
            re.compile(r"\{[A-Za-z_]+\}|`[^`]+`"),
        ),
        categories=frozenset({"security"}),
    ),
)


def _negated(text: str, start: int) -> bool:
    window = text[max(0, start - NEGATION_WINDOW_CHARS) : start]
    return bool(_NEGATION.search(window))


def _violates(rule: GuardRule, reply: str, ticket_text: str) -> bool:
    if rule.predicate is not None and rule.predicate(reply, ticket_text):
        return True
    for pattern in rule.patterns:
        for match in pattern.finditer(reply):
            if rule.negatable and _negated(reply, match.start()):
                continue
            return True
    return False


def check_reply(reply: str, category: str, *, ticket_text: str) -> list[GuardRule]:
    """Rules the reply breaks, in rule order (empty when it passes).

    `ticket_text` is everything the customer sent (subject, body, sender address); contact
    details in the reply must come from it.
    """
    return [
        rule
        for rule in RULES
        if (rule.categories is None or category in rule.categories)
        and _violates(rule, reply, ticket_text)
    ]
