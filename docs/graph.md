# Triage graph

`src/graph/` is a LangGraph `StateGraph`, compiled once per process with a checkpointer. Each ticket is one thread (`thread_id` = ticket id). The graph has no tools and does no streaming.

```mermaid
flowchart LR
  A([ticket]):::io --> B[ingest]:::svc
  B --> C{{"triage: LLM call"}}:::llm
  B -.->|empty input| E[fallback]:::err
  C --> D{"validate: JSON, schema, reply guard"}:::dec
  C -.->|"model error after client retries"| E
  D -->|valid| F[policy]:::svc
  D -->|"invalid, attempts left"| C
  D -.->|"invalid, attempts used up"| E
  E --> F
  F --> G["human_review: interrupt()"]:::api
  G --> H[finalize]:::svc
  H --> I([approved or rejected]):::io
  G -.- M[(checkpointer: SQLite or memory)]:::mem
  classDef io fill:#FAFAFA,stroke:#616161,color:#212121
  classDef api fill:#E3F2FD,stroke:#1565C0,color:#0D47A1
  classDef svc fill:#E8F5E9,stroke:#2E7D32,color:#1B5E20
  classDef llm fill:#F3E5F5,stroke:#6A1B9A,color:#4A148C
  classDef mem fill:#ECEFF1,stroke:#455A64,color:#263238
  classDef dec fill:#FFFDE7,stroke:#F9A825,color:#F57F17
  classDef err fill:#FFEBEE,stroke:#C62828,color:#B71C1C
```

Legend: stadium = input/outcome, hexagon = model call, rhombus = decision, cylinder = storage, dashed = error path.

## Nodes

| Node | What it does |
| --- | --- |
| `ingest` | Re-validates the ticket with Pydantic (a bad record is salvaged and flagged `malformed_record`). Normalizes whitespace and drops invisible characters. Flags likely prompt injection and defuses `<ticket>` tags. Flags `empty_input` when the body is blank. Truncates subject + body to `MAX_INPUT_CHARS` and flags `truncated`. Resets every per-run field. No model call. |
| `triage` | The single model call, using the prompt `triage-v2` (`src/prompts/triage.py`). A retry adds the previous rejection reason in one line. A transport failure, once the OpenAI client's own retries are used up, is recorded and routed to `fallback`. |
| `validate` | Extracts the JSON object from the raw text (fences, prose, cut-off output) and fixes only unambiguous slips (enum case and spacing, `feature request`, a multi-line summary, `"85%"`). Validates against `ModelTriage` and runs the reply guard (`src/graph/reply_guard.py`). Any failure is invalid and becomes a retry until `MAX_LLM_ATTEMPTS` calls are used. |
| `fallback` | Keyword triage (`src/graph/rules.py`) with a fixed safe reply. Confidence is at most 0.3. Records why it ran: `empty_input`, `model_error` or `invalid_output`. |
| `policy` | Applies the final confidence formula and sets escalation and reasons (see below). Sets the status to `pending_review`. |
| `human_review` | `interrupt(payload)` is its first statement: nothing runs before it, because the node re-runs from the top on resume. Resumed with `Command(resume=ReviewDecision)`. |
| `finalize` | Stores the status (`approved`/`rejected`), the final reply (an edited reply wins), the category and priority overrides, and the time. It never sends anything. |

Routers are small named functions in `src/graph/builder.py`. The longest path is 11 steps, under `GRAPH_RECURSION_LIMIT` (25).

## Confidence and escalation (`policy`)

```text
confidence = model_confidence
             x 0.85 ** (attempts - 1)    retries needed
             x 0.5   if injection is suspected
             x 0.8   if the text was truncated
             x 0.8   if the record was malformed
fallback triage: capped at 0.3
```

A ticket is escalated when confidence is below `CONFIDENCE_THRESHOLD` (0.6), when the fallback ran, when injection is suspected, or when the category is `security`. The reasons are stored and shown in the UI. Escalation sorts and flags the queue. It never skips the human review.

## State

`src/graph/state.py`: a `TypedDict` of plain JSON values. Nodes re-validate what they read with the Pydantic models, so the checkpointer never pickles custom classes.

- **Per-attempt fields** (`errors`, `invalid_outputs`, `guard_hits`, `guard_ms`, `llm_latency_ms`) accumulate through reducers. An update of `None` resets them, and `ingest` sends that reset, together with blank triage and review fields, at the start of every run. A re-triaged thread therefore reflects only its latest run.

## Memory

`src/graph/memory.py` opens the checkpointer named by `GRAPH_MEMORY_BACKEND`:
- **`sqlite`** (default): `files/checkpoints.sqlite`, an `AsyncSqliteSaver` on one aiosqlite connection opened in the app lifespan. Its asyncio lock serializes access. The review queue survives restarts.
- **`memory`**: for tests, and always for the eval.

## Who drives the graph

`src/services/triage.py` (`TriageService`) starts runs, builds the queue from graph state and resumes threads. Routes never import the graph. The eval (`eval/runner.py`) runs the same compiled graph with an in-memory saver up to the interrupt and never resumes it.
