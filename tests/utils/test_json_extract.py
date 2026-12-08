"""Raw-text JSON extraction: fences, prose, nesting, truncation, empty and missing output."""

from __future__ import annotations

import pytest

from src.utils.json_extract import JsonExtractionError, extract_json_object


@pytest.mark.parametrize(
    "text",
    [
        '{"category": "bug"}',
        '  {"category": "bug"}  \n',
        'Sure! Here is the triage:\n{"category": "bug"}\nHope this helps.',
        '```json\n{"category": "bug"}\n```',
        '```\n{"category": "bug"}\n```',
        'Text before ```JSON\n{"category": "bug"}``` and after',
        'Note {not json} then {"category": "bug"}',
    ],
)
def test_finds_the_object(text: str) -> None:
    assert extract_json_object(text) == {"category": "bug"}


def test_braces_inside_strings_do_not_confuse_the_scanner() -> None:
    text = 'prefix {"summary": "use {braces} and \\"quotes\\"", "n": {"k": 1}} suffix'
    assert extract_json_object(text) == {"summary": 'use {braces} and "quotes"', "n": {"k": 1}}


def test_fenced_object_wins_over_prose_braces() -> None:
    text = 'The {template} is below.\n```json\n{"category": "other"}\n```'
    assert extract_json_object(text) == {"category": "other"}


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("", "empty output"),
        ("   \n ", "empty output"),
        (None, "empty output"),
        ("I cannot help with that request.", "no JSON object found"),
        ('{"category": "bug", "summary": "cut o', "truncated JSON object"),
        ("{'category': 'bug'}", "invalid JSON"),
        ('{"category": "bug",}', "invalid JSON"),
        ('["bug", "high"]', "no JSON object found"),
    ],
)
def test_reports_a_one_line_reason(text: str | None, reason: str) -> None:
    with pytest.raises(JsonExtractionError) as info:
        extract_json_object(text)
    assert reason in str(info.value)
    assert "\n" not in str(info.value)
