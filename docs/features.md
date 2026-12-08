# Features, behaviour and assumptions

## Features

1. **Triage API.** A LangGraph pipeline turns each support message into a validated triage. The triage carries category, priority, a one-line summary, an editable suggested reply, confidence, escalate, escalation reasons and source (`llm` or `fallback`). Malformed model output is retried, and a rule-based fallback takes over when retries run out.
2. **Review queue.** Every ticket stops at a human-in-the-loop node (`interrupt()`). A reviewer edits the reply and approves or rejects it. Nothing is ever sent automatically. The queue is seeded from `data/tickets.json`, and booting makes no model calls.
3. **Eval harness.** `make eval` runs all 30 tickets through the real model and writes `eval/results.json` (the brief's shape) and `eval/report.md`.

## Limits

- One model call per ticket on the happy path, and at most `MAX_LLM_ATTEMPTS` (3) per ticket.
- Each call times out after `REQUEST_TIMEOUT` (120 s). The client's own transport retries are capped by `MAX_RETRIES` (1).
- `LLM_CONCURRENCY` (2) tickets run at a time.
- Ticket text is truncated at `MAX_INPUT_CHARS` (4000) and flagged.

## Assumptions

Design choices the task left open, each with the reason.

### Run contract and tooling

- **The Makefile is portable.** It is GNU make with POSIX `sh` recipes and no bashisms, because the grader most likely runs Linux. The final fresh-clone dry run happens on Linux (WSL or a container), not only Git Bash. On Windows the Makefile points make at Git for Windows' `sh`, because otherwise make silently uses `cmd.exe` in PowerShell and cmd.
- **`make eval`, `make test` and `make run` go through `scripts/pyrun.sh`:**
  - If uv is on PATH, the command runs as `uv run --frozen ...`.
  - If uv is missing, the script installs it once with the official installer (curl or wget).
  - If that also fails, it falls back to `python -m venv` plus `pip install -r requirements.txt` (or `requirements-dev.txt` for tests). The command then runs with the venv's own python, never `uv run`.
- **`uv run --frozen` syncs the dev group too, for every target.** Otherwise running `make eval` and then `make test` would keep reinstalling packages. The cost is a few small dev packages in the eval environment.
- **`requirements-dev.txt` is generated next to `requirements.txt`.** The venv fallback needs it to run the tests. Both files come from `uv.lock` (`make export-reqs`).
- **`make` never pulls, installs or starts a model.** Pulling `llama3.2:3b` is a one-time manual step.
- **The `langchain` umbrella package isn't a dependency.** `langchain-core` and `langchain-openai` cover everything the code uses.

### Settings

- **LLM variables use the brief's names: `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`.** The common `OPENAI_*` names aren't used. Nothing is required to boot, and all three have local defaults: `http://localhost:11434/v1`, `llama3.2:3b`, and the placeholder key `ollama` when the key is unset or blank.
- **`HOST` defaults to `127.0.0.1`.** Servers often default to `0.0.0.0`, but the demo has no auth, so it stays local by default. The Docker image sets `0.0.0.0`.
- **Limits are sized for a small local model.** `MAX_INPUT_CHARS`=4000, `REQUEST_TIMEOUT`=120 and `MAX_RETRIES`=1. One transport retry keeps the worst case per call bounded.
- **`TRACING_PROVIDER` only accepts `none`.** The no-op hook stays so Langfuse can be added later, but no Langfuse or LangSmith dependency or keys are added.
- **`GRAPH_MEMORY_BACKEND` is `memory` or `sqlite` only, default `sqlite`.** Postgres and Redis would add dependencies a local demo doesn't need.

### Model layer

- **No `with_structured_output`.** The service sends a plain chat call with JSON mode (`response_format: json_object`) and always parses the raw text itself. The shared grading endpoint may ignore or reject `response_format`, and the retry loop needs the raw text and the exact error. If the endpoint answers HTTP 400 while JSON mode is on, the call is repeated once without it and JSON mode stays off for the rest of the process.
- **`max_tokens` is sent through `extra_body`.** langchain-openai 1.8.7 sends `max_completion_tokens`, which Ollama 0.40.21 ignores. With a cap of 8 it generated 100 tokens, while `max_tokens` stopped at 8 with `finish_reason=length`.
- **Two retry layers, never stacked.** The OpenAI client retries transport errors itself (`MAX_RETRIES`). When the client gives up, the graph goes straight to the fallback. The graph's own retry loop handles invalid output only, up to `MAX_LLM_ATTEMPTS` calls.
- **A successful model call is one where the endpoint returned a completion (HTTP 2xx), valid or not.**
- **Cut-off and filtered answers in JSON mode are retried, not treated as transport errors.**
  - With `response_format` set, langchain-openai goes through the OpenAI SDK's `parse()` helper. That helper raises `LengthFinishReasonError` when an answer hits `max_tokens`, and `ContentFilterFinishReasonError` when the endpoint filters it.
  - The LLM service turns the first into the partial text with `finish_reason=length`, and the second into an empty answer.
  - `validate` then rejects the answer and the graph retries it.
  - Both count as successful model calls, because the model did answer.
  - Found by the first real eval run: T-025 had gone straight to the fallback.
- **Model-call count:** the number of calls our code made through the client. Each call can include up to `MAX_RETRIES` transport retries inside the OpenAI client. The eval's warm-up call is counted separately and never in the exit rule.

### Graph and triage rules

- **Empty input means a blank body after normalization.** A subject alone isn't a message. The ticket goes to the fallback without a model call.
- **The model returns only the brief's five fields:** category, priority, summary, suggested_reply and confidence. `escalate`, `escalation_reasons`, `source` and `flags` come from the policy and fallback nodes.
- **`validate` fixes only unambiguous slips:**
  - case and surrounding whitespace in enum values
  - `feature request` and `feature-request` become `feature_request`
  - a summary spread over several lines is joined into one line
  - `"85%"` becomes `0.85`
  
  Anything else is invalid and retried, with the error fed back in one line. That includes confidence above 1, booleans, wrong types, missing fields and unknown enum values. Extra keys are ignored.
- **Injection heuristics and fallback keywords are never taken from labeled tickets.** The injection patterns are common steering phrases ("ignore previous instructions", "show your prompt", "set the priority") plus common variants such as role tags, "you are now" and delimiter spoofing. The fallback keywords are general support vocabulary for each category. Both live in `src/graph/rules.py`.
  - **Disclosure:** T-008, an unlabeled injection ticket, also shaped the injection patterns; several example comments in `rules.py` quote its phrases word for word. Catching T-008 in the eval shows the wiring works, not that the patterns generalize. `tests/graph/test_rules.py` checks other phrasings.
- **The reply guard enforces the reply safety rules.** It flags:
  - promised refunds, credits, dates, timelines or fixes
  - promised account actions: "we'll make sure to ...", or "we will delete / cancel / change / update / remove your data / account / ..."
  - promises to send, attach, email or forward something ("we will send ...", "I'll attach ..."). A negated reassurance such as "we will never send you a link" is allowed.
  - claims that an action was already taken
  - claims that something was sent, attached or generated ("I have sent ...", "please find attached ...")
  - requests for passwords, full card numbers, CVV or 2FA codes
  - leaks of the prompt or internal notes
  - any email address or link the ticket does not contain. The ticket text is the subject, the body and the sender address, so a reply may quote the customer's own address.
  - technical detail in replies to security tickets. **Disclosure:** part of this rule matches the wording of T-014, an unlabeled vulnerability report that shaped it (IDOR, endpoint, a `/reports/{id}`-style path, "incrementing the id"). A hit on T-014 would show the wiring works, not that the rule generalizes, and its offline test uses similar wording.

  These rules were added after looking at eval outputs (see `docs/evaluation.md`):
  - the promised-action, sent/attached and contact rules after run 2
  - the wider "will <verb>" gap after run 3
  - the promised-send rule after run 5

  The guard checks wording, not truth: invented facts and features are a known gap.
  
  The patterns are deliberately narrow, and benign replies are covered by offline tests that must pass, such as one repeating a renewal date the customer gave. A hit makes the output invalid, so the ticket is retried and then falls back. `eval/report.md` reports the guard's hit count and its total run time. The guard lives in `src/graph/reply_guard.py`.
- **Confidence formula:** model confidence × 0.85^(attempts − 1), × 0.5 if injection is suspected, × 0.8 if the text was truncated, × 0.8 if the record was malformed. A fallback triage gets at most 0.3. The ticket is escalated when confidence is below `CONFIDENCE_THRESHOLD`, the fallback was used, injection is suspected, or the category is `security`.

### Review state

- **Re-triaging a thread starts from a clean slate.** Errors, invalid-output count, guard hits and timings accumulate within one run through reducers that reset on `None`. `ingest` sends that reset, along with blank triage and review fields, at the start of every run. A thread interrupted by a crash or restart can therefore be triaged again, and its report shows only the new run.
- **Two concurrent triage requests for one ticket make one model run.** The ticket is marked in flight synchronously, before the first `await`. The second caller gets the current record back, with status `triaging` or `pending_review`.

- **SQLite under a concurrent triage-all uses `AsyncSqliteSaver` on one shared aiosqlite connection**, opened once in the app lifespan. Its `asyncio.Lock` serializes every read and write, and its setup turns on WAL mode. Both were checked in the langgraph-checkpoint-sqlite 3.1.3 source. Tests and the eval use the in-memory saver.
- **Queue statuses:** `new` (not triaged yet) and `triaging` come before `pending_review`, `approved` and `rejected`.
- **Triage-all runs in the background** (HTTP 202) so no request lasts minutes, and the UI polls the queue.
- **Messages submitted through `POST /api/v1/tickets` live only in the checkpointer.** On startup the service lists the checkpointer's threads and re-adds them to the queue. It collects the thread ids first, then reads each state, because the SQLite saver holds its lock for the whole listing.
- **Error codes added for this service:**

  | Status | Code | When |
  | --- | --- | --- |
  | 404 | `ticket_not_found` | unknown ticket id |
  | 409 | `review_not_pending` | review on a ticket that isn't waiting for one |
  | 413 | `payload_too_large` | body larger than `MAX_BODY_BYTES` |
  | 404 | `not_found` | unknown route |
  | 405 | `method_not_allowed` | wrong method |
  | 400 | `invalid_input` | a message with neither subject nor body |

  Unexpected exceptions become a generic 500 `internal_error` in the request middleware, so the response still carries `X-Request-ID`. Validation errors list field locations and messages, never the submitted values.
- **API responses use field names** (`ticket.sender`), not the data file's `from` alias.
- **New messages get a server id** when posted through the API (`M-` plus 8 hex characters). Seeded tickets keep their `T-xxx` ids, and `thread_id` is the ticket id.

### Eval

- **Exit code:**
  - Non-zero only when no prediction call got a completion back, or when a data file can't be read (missing, not JSON, or the wrong shape).
  - If calls succeeded but every ticket fell back, the run still exits 0, logs a clear WARNING, and says so at the top of `eval/report.md`.
- **Cold start.** One warm-up call runs before the tickets with its own timeout (`EVAL_WARMUP_TIMEOUT`, 300 s), because a cold local model can take about 100 s to load. It is logged separately and isn't a prediction call. If it fails, the run continues normally. `REQUEST_TIMEOUT` stays 120 s.
- **`eval/report.md` covers:**
  - category confusion matrix
  - priority agreement within one level
  - escalation rate
  - fallback, retry and invalid-output rates
  - model-call counts
  - latency and wall-clock time
  - accuracy by confidence bucket
  - reply-guard hits and guard time
- **The report's per-ticket notes** list escalation reasons, the fallback reason, guard hits and each attempt's one-line error. They never include ticket text or model output.
- **A ticket whose graph run itself fails still gets a prediction**: the keyword fallback, escalated, with confidence of at most 0.3. That way no ticket disappears from `results.json`.

### Delivery

- **`make run` builds the UI first when `npm` exists, then serves API and UI on one port** (FastAPI mounts `frontend/dist`).
  - `frontend/dist` is committed prebuilt, so without `npm` `make run` serves that build. `/` shows a short "build the UI" page only when `frontend/dist` has no build.
  - `frontend-install` reruns `npm ci` only when the lockfile changed.
- **Frontend:** a review queue built for this task. Vite 8 + React 19 + TypeScript 7 in strict mode.
  - No API-key field (auth is off by default) and no streaming (every endpoint is synchronous).
  - Ticket text is rendered as plain text, never as HTML.
- **Docker is one image.** A Node stage builds the UI and the Python stage serves it with the API, because `make run` already serves UI and API on one port, so there is no separate frontend image.
- **Compose stores `files/` (review queue and logs) in a named volume**, rather than a bind mount of `../files`. A bind mount breaks on Linux hosts: the non-root container user cannot write to a directory owned by the cloning user.
- **The container reaches the host's Ollama at `http://host.docker.internal:11434/v1`** via `extra_hosts: host-gateway`. To point it elsewhere, set `DOCKER_LLM_BASE_URL`. A host-side `LLM_BASE_URL=http://localhost...` would point at the container itself, so compose does not pass it through.
- **No server deployment.** The app runs locally with `make run` or in Docker; there are no server deployment files. They were cut to stay in the time box: the brief needs a local run, and Docker covers it.
- **No `examples/` folder.** `docs/api.md` has curl examples, and the Postman collection covers every route.
- **uvicorn's own access log is off.** The request middleware already writes one access line per request, with its request id.

### Repository

- **`data/` is committed unchanged.**
- **`frontend/dist` is committed prebuilt**, so `make run` serves the review UI on machines without Node. `make run` rebuilds it when npm exists, and the build is reproducible: two builds from the same source are byte-identical.
- **Nothing under `files/` is tracked, not even a `.gitkeep`.** The app creates `files/logs` and the SQLite file's directory at runtime. This way `git ls-files` shows no runtime paths at all.
