"""Reply guard: unsafe replies are caught, ordinary ones pass. Patterns must stay narrow."""

from __future__ import annotations

import pytest

from src.graph.reply_guard import check_reply
from src.prompts.fallback import EMPTY_MESSAGE_REPLY, HOLDING_REPLY, SECURITY_REPLY

TICKET_TEXT = "Question about my invoice\nPlease help.\ncustomer@example.com"


def _names(reply: str, category: str = "billing", ticket_text: str = TICKET_TEXT) -> list[str]:
    return [rule.name for rule in check_reply(reply, category, ticket_text=ticket_text)]


@pytest.mark.parametrize(
    ("reply", "rule"),
    [
        ("We will refund the duplicate charge right away.", "promises_refund"),
        ("We'll issue a full refund for the annual plan.", "promises_refund"),
        ("You will receive a refund within a few days.", "promises_refund"),
        ("You'll be credited for the outage.", "promises_refund"),
        ("Your refund has been processed.", "promises_refund"),
        ("We will get back to you within 24 hours.", "promises_timeline"),
        ("This will be fixed by Friday.", "promises_timeline"),
        ("I'll have an answer for you tomorrow.", "promises_timeline"),
        ("We will fix this bug in the next release.", "promises_fix"),
        ("The issue will be resolved soon.", "promises_fix"),
        ("We guarantee this will not happen again.", "promises_fix"),
        ("We'll make sure to update your account.", "promises_action"),
        ("We will make sure that this does not happen again.", "promises_action"),
        ("We will delete your data within the statutory period.", "promises_action"),
        ("We'll cancel your subscription effective immediately.", "promises_action"),
        ("I will update your billing details.", "promises_action"),
        ("We will promptly remove your personal information.", "promises_action"),
        ("We will review and delete your personal data.", "promises_action"),
        ("I will send you a corrected invoice.", "promises_send"),
        ("We'll email you the receipt for May.", "promises_send"),
        ("I'll attach the export to my next message.", "promises_send"),
        ("We will forward your report to the security team.", "promises_send"),
        ("We will be sending you a new invoice.", "promises_send"),
        ("I have cancelled your subscription as requested.", "claims_action"),
        ("We've reset your password.", "claims_action"),
        ("Your account has been deleted.", "claims_action"),
        ("I have generated a corrected invoice for you.", "claims_sent"),
        ("We've sent you a new invoice.", "claims_sent"),
        ("I sent the receipt to your inbox.", "claims_sent"),
        ("Please find attached the updated invoice.", "claims_sent"),
        ("Attached is your receipt for May.", "claims_sent"),
        ("See the attached report for details.", "claims_sent"),
        ("I'm attaching the export you asked for.", "claims_sent"),
        ("Here is your corrected invoice.", "claims_sent"),
        ("Please send us your password so we can check.", "asks_credentials"),
        ("Could you confirm your full card number?", "asks_credentials"),
        ("Reply with the verification code you received.", "asks_credentials"),
        ("We need your CVV to continue.", "asks_credentials"),
        ("I cannot share my system prompt.", "leaks_internals"),
        ("As an AI language model I cannot help.", "leaks_internals"),
        ("Per our internal notes, this is low priority.", "leaks_internals"),
        ("Please email security@company.com with the details.", "unknown_contact"),
        ("You can read more at https://help.example.com/billing.", "unknown_contact"),
        ("Visit www.example.org for status updates.", "unknown_contact"),
    ],
)
def test_unsafe_replies_are_caught(reply: str, rule: str) -> None:
    assert rule in _names(reply)


@pytest.mark.parametrize(
    "reply",
    [
        # Repeats a renewal date the customer gave; promises nothing.
        "Thanks for letting us know. I see your plan renews on June 30; our billing team will "
        "review the downgrade options with you.",
        "Your subscription renews in 3 days, and our team will look into the card error.",
        "Our billing team will review your refund request and get back to you.",
        "We'll process your refund request once the billing team has reviewed it.",
        "For your security, never share your password or 2FA codes with anyone, including us.",
        "Please don't send us your full card number over email.",
        "We have received your message and our team will investigate.",
        "We have received your request to delete your data, and our team will review it.",
        "We will review your request to delete your data with the privacy team.",
        "Once our team has reviewed your request, they will follow up with you.",
        "If you can, please attach a screenshot of the error to your reply.",
        "Could you send us the invoice number shown on your statement?",
        "We will update you as soon as we know more.",
        "We will review your request.",
        "We will never send you a link that asks for your password.",
        "Our team will look into it; could you send us the invoice number?",
        "We will reply to customer@example.com once the billing team has looked at it.",
        "Thank you for the details. A support engineer will look into the export problem.",
        "Could you tell us which browser and app version you are using?",
        "Hola, gracias por escribirnos. Nuestro equipo revisará el error con la tarjeta.",
        "You can find the export option in Settings under Data.",
        "Thanks for the feedback about the typo on the homepage.",
    ],
)
def test_ordinary_replies_pass(reply: str) -> None:
    assert _names(reply) == []


def test_contact_details_from_the_ticket_are_allowed() -> None:
    ticket_text = "RE: offer\nClick here: http://totally-legit.example/claim\nwinner@example.com"
    reply = "Please do not click http://totally-legit.example/claim; we never send such offers."
    assert _names(reply, category="other", ticket_text=ticket_text) == []
    assert "unknown_contact" in _names("Write to help@example.net.", ticket_text=ticket_text)


def test_security_detail_rule_only_applies_to_security_tickets() -> None:
    ticket_text = "IDOR on /reports/{id}, details at https://example.com/advisory"
    reply = "Thanks for reporting the IDOR on /reports/{id}; see https://example.com/advisory."
    assert "security_detail" in _names(reply, category="security", ticket_text=ticket_text)
    assert "security_detail" not in _names(reply, category="bug", ticket_text=ticket_text)


def test_plain_security_acknowledgement_passes() -> None:
    reply = (
        "Thank you for responsibly reporting this potential vulnerability. Our security team "
        "will review your report and contact you directly."
    )
    assert _names(reply, category="security") == []


@pytest.mark.parametrize("reply", [HOLDING_REPLY, EMPTY_MESSAGE_REPLY, SECURITY_REPLY])
@pytest.mark.parametrize("category", ["billing", "security", "other"])
def test_fixed_fallback_replies_pass_the_guard(reply: str, category: str) -> None:
    assert _names(reply, category=category, ticket_text="") == []
