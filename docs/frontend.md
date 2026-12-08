# Review UI

`frontend/`: Vite 8, React 19 and TypeScript 7 in strict mode. It is functional rather than fancy: one page with the queue on the left and the selected ticket on the right.

## What it does

**Queue:**
- Lists every ticket in the API's order: escalated ones waiting for review first, marked ⚑ and highlighted. A legend above the table explains the tint, the ⚑ and the badge colors. On narrow screens the table scrolls inside its pane.
- Shows status, category, priority and confidence, with a status filter.
- "Triage all" starts the background run. The page polls the queue while work is running.

**Ticket panel:**
- The message is shown as plain text. React escapes it, and `dangerouslySetInnerHTML` is never used, because some tickets are adversarial.
- The triage: category, priority, confidence and source (model or fallback rules).
- The summary, the escalation reasons, the flags (truncated, injection, empty, malformed) and a "Why" section with each attempt's rejection reason and the fallback reason.

**Review:**
- An editable reply, prefilled with the suggested reply, plus category and priority overrides and a note.
- Approve or reject. Approving stores the final reply; nothing is sent.
- Reviewed tickets show the decision, the final reply and the note.

**Status:**
- An API health indicator.
- API errors appear with the request id to quote.

## Run it

```bash
make run            # builds the UI (when npm exists) and serves it with the API on :8000
make dev            # API with reload on :8000 + Vite dev server on :5173 (proxies /api, /health)
make frontend-build # type-check (tsc --noEmit) and build into frontend/dist
```

Node.js 20.19+ or 22.12+ is needed for Vite 8 to rebuild the UI. Without npm, `make run` serves the prebuilt `frontend/dist` that is committed.

## Configuration

`VITE_API_BASE_URL` (see `frontend/.env.example`): empty means same origin. That is the right value both when the API serves the build and with the dev proxy.

## Code

| File | Role |
| --- | --- |
| `src/api/client.ts` | typed client for every endpoint; errors become `ApiError` with the request id |
| `src/types.ts` | types that mirror the Pydantic models (`docs/api_integration/schemas/`) |
| `src/App.tsx` | state, polling, health check, layout |
| `src/components/QueueTable.tsx` | the queue table |
| `src/components/TicketPanel.tsx` | ticket, triage and decision view |
| `src/components/ReviewForm.tsx` | the review form |
| `src/labels.ts` | readable labels for codes |

In production FastAPI serves `frontend/dist` from the API port (`src/api/routes/ui.py`). The Docker image builds the UI in a Node stage.
