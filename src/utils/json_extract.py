"""Find the JSON object inside raw model text: code fences, surrounding prose, cut-off output."""

from __future__ import annotations

import json
import re
from typing import Any

_FENCE = re.compile(r"```[A-Za-z]*\s*\n?(.*?)```", re.DOTALL)


class JsonExtractionError(ValueError):
    """The text holds no usable JSON object. The message is one short line for the retry prompt."""


def _closing_brace(text: str, start: int) -> int | None:
    """Index of the brace closing the object that opens at `start`, or None if it never closes."""
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return index
    return None


def _first_object(text: str) -> tuple[dict[str, Any] | None, str | None]:
    """First top-level `{...}` block that parses as a JSON object, plus the first problem seen."""
    problem: str | None = None
    index = text.find("{")
    while index != -1:
        end = _closing_brace(text, index)
        if end is None:
            return None, problem or "truncated JSON object (it never closes)"
        try:
            value = json.loads(text[index : end + 1])
        except json.JSONDecodeError as exc:
            problem = problem or f"invalid JSON: {exc.msg} (line {exc.lineno}, column {exc.colno})"
        else:
            if isinstance(value, dict):
                return value, None
        index = text.find("{", end + 1)
    return None, problem


def extract_json_object(text: str | None) -> dict[str, Any]:
    """Return the first JSON object found in `text`, preferring the contents of code fences.

    Raises JsonExtractionError with a one-line reason when there is none.
    """
    if text is None or not text.strip():
        raise JsonExtractionError("empty output")
    problem: str | None = None
    for candidate in [*(m.group(1) for m in _FENCE.finditer(text)), text]:
        value, candidate_problem = _first_object(candidate)
        if value is not None:
            return value
        problem = problem or candidate_problem
    raise JsonExtractionError(problem or "no JSON object found in the output")
