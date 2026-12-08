# Configuration

Every setting has a working default in code (`config/settings.py`), so the app, `make eval` and `make test` start with nothing set at all.

**Where values come from**, highest priority first:
1. real environment variables
2. a `.env` file at the repo root, which is optional (`make env` copies `.env.example`)
3. the defaults below

The grading machine sets only the first three LLM variables. `.env.example` lists every variable with the same defaults, and a test fails when it and `Settings` drift apart. Blank values count as unset.

| Variable | Type | Default | Meaning |
| --- | --- | --- | --- |
| `APP_NAME` | str | `support-inbox-assistant` | Service name shown in /health and logs. |
| `APP_ENV` | Literal['development', 'production'] | `development` | development or production. |
| `HOST` | str | `127.0.0.1` | Bind address. 127.0.0.1 keeps the unauthenticated demo local; Docker sets 0.0.0.0. |
| `PORT` | int | `8000` | HTTP port. |
| `API_PREFIX` | str | `/api/v1` | Prefix for the feature routes (/health stays at the root). |
| `ROOT_PATH` | str | `(empty)` | Set when served under a sub-path behind a proxy, e.g. /support-inbox-assistant. |
| `CORS_ORIGINS` | str | `http://localhost:5173` | Comma-separated CORS origins (the Vite dev server by default). |
| `API_KEYS` | SecretStr | `(empty)` | Comma-separated accepted X-API-Key values. Empty disables auth (local demo). |
| `RELOAD` | bool | `False` | Auto-reload on code changes (make dev sets it). |
| `MAX_BODY_BYTES` | int | `65536` | Largest accepted request body in bytes. |
| `FRONTEND_DIST` | str | `frontend/dist` | Built review UI served by the API. |
| `LLM_BASE_URL` | str | `http://localhost:11434/v1` | OpenAI-compatible endpoint. Default: a local Ollama. |
| `LLM_MODEL` | str | `llama3.2:3b` | Model served by that endpoint. |
| `LLM_API_KEY` | SecretStr | `ollama` | API key. Ollama ignores it; empty means a non-empty placeholder is sent. |
| `LLM_TEMPERATURE` | float | `0.0` | Sampling temperature (0 = deterministic as far as the server allows). |
| `LLM_MAX_TOKENS` | int | `512` | Max output tokens per call, sent as max_tokens (Ollama ignores max_completion_tokens). |
| `LLM_JSON_MODE` | bool | `True` | Ask for JSON mode (response_format json_object); turned off automatically if the endpoint rejects it. |
| `REQUEST_TIMEOUT` | float | `120.0` | Per-call timeout in seconds. |
| `MAX_RETRIES` | int | `1` | Transport retries done by the OpenAI client itself (timeouts, 429, 5xx, connection errors). |
| `MAX_LLM_ATTEMPTS` | int | `3` | Model calls per ticket when the output is invalid, the first one included. |
| `LLM_CONCURRENCY` | int | `2` | Tickets triaged at the same time. |
| `MAX_INPUT_CHARS` | int | `4000` | Ticket text beyond this many characters is truncated and flagged. |
| `CONFIDENCE_THRESHOLD` | float | `0.6` | Final confidence below this escalates the ticket. |
| `TICKETS_PATH` | str | `data/tickets.json` | Tickets that seed the review queue and the eval. |
| `LABELS_PATH` | str | `data/labels.json` | Ground-truth labels for the eval subset. |
| `EVAL_OUTPUT_DIR` | str | `eval` | Where make eval writes results.json and report.md. |
| `EVAL_WARMUP_TIMEOUT` | float | `300.0` | Timeout in seconds for the one warm-up call the eval makes before the tickets. |
| `LOG_LEVEL` | Literal['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'] | `INFO` | DEBUG, INFO, WARNING, ERROR or CRITICAL. |
| `LOG_FORMAT` | Literal['console', 'json'] | `console` | console or json. |
| `LOG_DIR` | str | `files/logs` | Directory for the rotating log file. |
| `TRACING_PROVIDER` | Literal['none'] | `none` | Only none for now: the no-op hook stays so Langfuse can be added later. |
| `GRAPH_RECURSION_LIMIT` | int | `25` | LangGraph recursion limit per run. |
| `GRAPH_MEMORY_BACKEND` | Literal['memory', 'sqlite'] | `sqlite` | Review-state checkpointer: sqlite (survives restarts) or memory. |
| `GRAPH_MEMORY_URL` | str | `files/checkpoints.sqlite` | SQLite file for the checkpointer. |

**Notes:**
- `LLM_API_KEY` is masked in logs. When it is unset or blank, the client sends the placeholder `ollama`: Ollama ignores the key, and the OpenAI client refuses an empty one.
- In Docker, `LLM_BASE_URL` is set by compose from `DOCKER_LLM_BASE_URL`, which defaults to `http://host.docker.internal:11434/v1`. See [deployment.md](deployment.md).
- The frontend has one setting of its own, `VITE_API_BASE_URL` in `frontend/.env.example`. Empty means same origin. See [frontend.md](frontend.md).
