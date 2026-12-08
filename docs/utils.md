# Helpers

`src/utils/` holds pure helpers and data models: no business logic, and no imports from other `src` layers.

## `src/utils/json_extract.py`

**`extract_json_object(text: str | None) -> dict[str, Any]`**

Returns the first JSON object in raw model text. Code fences are tried first, then the whole text. The top-level scan skips braces inside strings. When there is no object, it raises `JsonExtractionError` with a one-line reason: `empty output`, `no JSON object found in the output`, `truncated JSON object (it never closes)` or `invalid JSON: <reason>`.

```python
extract_json_object('Sure!\n```json\n{"category": "bug"}\n```')  # {'category': 'bug'}
```

## `src/utils/text.py`

**`normalize_whitespace(text: str) -> str`**

NFC-normalizes the text, drops invisible and control characters, collapses runs of spaces and blank lines, and strips it. Line breaks are kept.

```python
normalize_whitespace("  Hi\u00a0 there\r\n\r\n\r\nbye ")  # 'Hi there\n\nbye'
```

**`one_line(text: str, max_chars: int) -> str`**

Joins everything into one line and cuts it with `...`.

```python
one_line("a\nb   c", 20)  # 'a b c'
```

## `src/utils/models.py`

The Pydantic v2 models for every JSON boundary:

| Model | For |
| --- | --- |
| `Ticket` | a ticket record (the data file's `from` is the `sender` field) |
| `Label`, `LabelsFile` | the labels file (its `_README` key is read as `readme`) |
| `ModelTriage` | the model's five fields |
| `TriageResult` | the model's fields plus escalate, reasons, source and flags |
| `ReviewDecision` | a reviewer's decision |
| `TicketRecord` | the queue's view of one ticket |
| `EvalMetrics`, `EvalPrediction`, `EvalDocument` | `eval/results.json`, with exactly the brief's fields |

It also holds the enums (`Category`, `Priority`, `Source`, `ReviewAction`, `TicketStatus`) and the flag constants.

## `src/utils/exceptions.py`

`AppError` (with `code` and `message`) and its subclasses:

| Exception | `code` |
| --- | --- |
| `InvalidInputError` | `invalid_input` |
| `UnauthorizedError` | `unauthorized` |
| `TicketNotFoundError` | `ticket_not_found` |
| `ReviewNotPendingError` | `review_not_pending` |
| `DataFileError` | `data_error` |
| `LLMError` | `llm_error` |
| `LLMTimeoutError` | `llm_timeout` |
| `LLMRateLimitError` | `llm_rate_limited` |
| `GraphExecutionError` | `graph_error` |

The API maps each code to an HTTP status (`src/api/error_handlers.py`).

## Deterministic rules (graph layer, not utils)

These encode triage policy, so they live in the graph layer:
- **`src/graph/rules.py`:** `looks_like_injection(text)`, `neutralize_delimiters(text)` and `fallback_triage(subject, body)`.
- **`src/graph/reply_guard.py`:** `check_reply(reply, category, *, ticket_text)`.
