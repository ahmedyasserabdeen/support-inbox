"""Fixed customer-facing texts used when the model output cannot be used.

They promise nothing (no refunds, dates or fixes), ask for no credentials and claim no action.
A reviewer still reads and approves every reply.
"""

from __future__ import annotations

HOLDING_REPLY = (
    "Thank you for contacting us. We have received your message, and a member of our "
    "support team will review it and follow up with you."
)

EMPTY_MESSAGE_REPLY = (
    "Thank you for reaching out. Your message reached us without any text. Could you reply "
    "with a few details about what you need help with?"
)

SECURITY_REPLY = (
    "Thank you for letting us know. Your report is going to our security team, who will "
    "review it and follow up with you directly. Please do not share further technical "
    "details over this channel."
)

EMPTY_MESSAGE_SUMMARY = "Empty message: no text to triage."
FALLBACK_SUMMARY = "Needs manual triage: {topic}"
