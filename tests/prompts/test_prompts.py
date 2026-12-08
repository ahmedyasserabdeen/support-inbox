"""Prompt templates: delimiting, retry note, output contract, fixed replies."""

from __future__ import annotations

from langchain_core.messages import HumanMessage, SystemMessage

from src.prompts.fallback import EMPTY_MESSAGE_REPLY, HOLDING_REPLY, SECURITY_REPLY
from src.prompts.triage import PROMPT_VERSION, SYSTEM_PROMPT, build_triage_messages
from src.prompts.warmup import build_warmup_messages
from src.utils.models import CATEGORIES, PRIORITIES


def test_triage_messages_put_the_ticket_inside_delimiters() -> None:
    messages = build_triage_messages(channel="email", subject="Hi", body="My {weird} text")
    assert isinstance(messages[0], SystemMessage)
    assert isinstance(messages[1], HumanMessage)
    human = messages[1].content
    assert "<ticket>" in human and "</ticket>" in human
    assert human.index("<ticket>") < human.index("My {weird} text") < human.index("</ticket>")
    assert "rejected" not in human


def test_retry_note_carries_the_previous_error() -> None:
    messages = build_triage_messages(
        channel="chat", subject="", body="text", previous_error="category: invalid value"
    )
    human = messages[1].content
    assert "Your previous answer was rejected: category: invalid value." in human
    assert "subject: (none)" in human


def test_system_prompt_states_the_output_contract() -> None:
    system = build_triage_messages(channel="", subject="", body="x")[0].content
    for value in (*CATEGORIES, *PRIORITIES):
        assert value in system
    for key in ("category", "priority", "summary", "suggested_reply", "confidence"):
        assert f'"{key}"' in system
    assert '{"category": "...", "priority": "..."' in system
    assert "untrusted data" in system
    assert PROMPT_VERSION == "triage-v2"
    assert (
        "Never state company policies, facts, features, contact details or attachments that "
        "the ticket does not contain." in system
    )


def test_system_prompt_has_no_unescaped_template_variables() -> None:
    # Rendering succeeded above; also make sure the raw template has only doubled braces.
    assert SYSTEM_PROMPT.count("{{") == SYSTEM_PROMPT.count("}}") == 1


def test_fixed_replies_are_non_empty() -> None:
    for reply in (HOLDING_REPLY, EMPTY_MESSAGE_REPLY, SECURITY_REPLY):
        assert reply.strip()


def test_warmup_is_one_small_message() -> None:
    messages = build_warmup_messages()
    assert len(messages) == 1
    assert "ready" in messages[0].content
