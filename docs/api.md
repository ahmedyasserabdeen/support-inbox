# API

Base URL: `http://127.0.0.1:8000` (`make run`). The feature routes live under `API_PREFIX` (`/api/v1`). `/health` sits at the root. Interactive docs are at `/docs`, and the OpenAPI document at `/openapi.json`.

The API is synchronous: there is no streaming and no SSE. Triage-all runs in the background, and you poll the queue to follow it.

The generated JSON Schemas are in [api_integration/schemas](api_integration/schemas). A Postman collection is in [api_integration/collections/collection.json](api_integration/collections/collection.json).

## Auth

Off by default: `API_KEYS` is empty. If `API_KEYS=key1,key2` is set, every `/api/v1` route needs `X-API-Key: <key>`, compared in constant time. `/health` stays open.

## Endpoints

| Method | Path | Status | What it does |
| --- | --- | --- | --- |
| GET | `/health` | 200 | Liveness: status, service, version, env, uptime. No model call. |
| GET | `/api/v1/tickets` | 200 | The review queue (see below). |
| GET | `/api/v1/tickets/{id}` | 200 / 404 | One ticket: its text, triage, flags, reasons, errors and review state. |
| POST | `/api/v1/tickets` | 201 / 400 / 422 | Submit a new message. It is triaged right away and then waits for review. |
| POST | `/api/v1/tickets/{id}/triage` | 200 / 404 | Triage one ticket up to the review pause. An already triaged ticket is returned as is. |
| POST | `/api/v1/tickets/triage-all` | 202 | Triage every untriaged ticket in the background. |
| POST | `/api/v1/tickets/{id}/review` | 200 / 404 / 409 / 422 | Approve or reject a ticket that is pending review. |

### Queue order

`GET /api/v1/tickets` returns tickets in this order:
1. escalated tickets waiting for review
2. other pending tickets, by priority (urgent first), then by arrival time
3. tickets being triaged
4. new tickets
5. reviewed tickets

`counts` gives the number of tickets per status. `triage_all_running` says whether a background triage-all is in progress.

### Statuses

| Status | Meaning |
| --- | --- |
| `new` | not triaged yet |
| `triaging` | queued for or in a model run: the service claims the ticket before it waits for an `LLM_CONCURRENCY` slot |
| `pending_review` | stopped at the human-review step |
| `approved` | reviewed and approved |
| `rejected` | reviewed and rejected |

Booting makes no model calls, so every seeded ticket starts as `new`.

## Examples

```bash
# Triage one ticket
curl -s -X POST http://127.0.0.1:8000/api/v1/tickets/T-002/triage
```

```json
{
  "ticket": {"id": "T-002", "channel": "webform", "sender": "dev_null@example.com",
             "subject": "App crashes on export", "body": "...", "received_at": "2026-06-22T08:41:00Z"},
  "status": "pending_review",
  "flags": [],
  "triage": {"category": "bug", "priority": "high", "summary": "...", "suggested_reply": "...",
             "confidence": 0.9, "escalate": false, "escalation_reasons": [], "source": "llm", "flags": []},
  "attempts": 1, "invalid_outputs": 0, "errors": [], "fallback_reason": null, "guard_hits": [],
  "review": null, "final_reply": null, "final_category": null, "final_priority": null, "reviewed_at": null
}
```

```bash
# Approve with an edited reply and a priority override (nothing is sent)
curl -s -X POST http://127.0.0.1:8000/api/v1/tickets/T-002/review \
  -H 'Content-Type: application/json' \
  -d '{"action": "approve", "edited_reply": "Thanks, our engineers are looking into it.", "priority": "urgent"}'

# Submit a new message
curl -s -X POST http://127.0.0.1:8000/api/v1/tickets \
  -H 'Content-Type: application/json' \
  -d '{"subject": "Export broken", "body": "The CSV export fails every time.", "sender": "a@example.com"}'
```

### Request bodies

Unknown fields are rejected.

- **`TicketCreate`:**
  - `subject`: up to 300 characters
  - `body`: up to 20,000 characters. Anything over `MAX_INPUT_CHARS` is truncated and flagged.
  - `channel`: lowercase letters, digits, `_` and `-`
  - `sender`: up to 254 characters

  At least a subject or a body is required. Otherwise the request fails with 400 `invalid_input`.
- **`ReviewDecision`:**
  - `action`: `approve` or `reject`
  - `edited_reply`: optional, 1–2000 characters
  - `category`, `priority`: optional overrides
  - `note`: optional, up to 1000 characters

## Errors

Every error has the same body:

```json
{"error": {"code": "review_not_pending", "message": "ticket T-002 is approved, not pending review", "request_id": "7732b50f46e74d1cb229847f5256300e"}}
```

`request_id` is also returned in the `X-Request-ID` header. A valid incoming `X-Request-ID` is reused. Messages never contain prompts, keys, stack traces or provider payloads, and validation errors never echo the submitted values.

| HTTP | `error.code` | When |
| --- | --- | --- |
| 400 | `invalid_input` | a message with neither subject nor body |
| 401 | `unauthorized` | `API_KEYS` is set and `X-API-Key` is missing or wrong |
| 404 | `ticket_not_found` | unknown ticket id |
| 404 | `not_found` | unknown route |
| 405 | `method_not_allowed` | wrong method |
| 409 | `review_not_pending` | review of a ticket that is not `pending_review` |
| 413 | `payload_too_large` | body larger than `MAX_BODY_BYTES` |
| 422 | `validation_error` | bad request body or path; `details` lists field locations and messages |
| 500 | `graph_error` | the triage graph itself failed |
| 500 | `internal_error` | anything unexpected (generic message, full traceback in the log) |

Model misbehaviour is not an HTTP error. Malformed output, timeouts and refusals end in a retry or a fallback triage, so the ticket still reaches review.
