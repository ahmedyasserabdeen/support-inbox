# support-inbox-assistant

## Overview

First-pass triage for a support inbox. Each message gets a `category`, a `priority`, a one-line `summary`, an editable `suggested_reply`, a `confidence` from 0 to 1 and an `escalate` flag with its reasons.
A human reviews every ticket in a review queue: edit the reply, then approve or reject. Nothing is ever sent automatically.
It runs on a local `llama3.2:3b` through any OpenAI-compatible endpoint, and ships with an eval harness over the 30 provided tickets.

## Install & run

**Prerequisites:**
- **GNU make and a POSIX `sh`.** On Windows, install GNU Make and Git for Windows; the Makefile finds Git's `sh`, so it also runs from PowerShell.
- **Python 3.10+ or [uv](https://docs.astral.sh/uv/).** Every command uses uv when it is there, installs it once when it is not, and otherwise falls back to a venv with pip.
- **[Ollama](https://ollama.com) serving `llama3.2:3b`**, set up once by hand: `ollama pull llama3.2:3b`. The app never pulls, installs or starts a model.
- **Optional: Node.js 20.19+ or 22.12+ with npm.** The review UI ships prebuilt in `frontend/dist`, so `make run` serves it without Node. With npm, `make run` rebuilds it first.
- **Optional: Docker.**

```bash
make run         # API + review UI on http://127.0.0.1:8000 (booting makes no model calls)
make test        # offline test suite: fake model, no network
make docker-up   # the same app in one container on :8000 (make docker-down stops it)
```

`meta.yaml` declares `make run`, `make eval` and `make test`. For setup details see [docs/installation.md](docs/installation.md); for every command see [docs/running.md](docs/running.md); for Docker see [docs/deployment.md](docs/deployment.md).

## Environment variables

Only these three matter, and each has a local default, so no `.env` is needed:

| Variable | Default | Meaning |
| --- | --- | --- |
| `LLM_BASE_URL` | `http://localhost:11434/v1` | OpenAI-compatible endpoint |
| `LLM_MODEL` | `llama3.2:3b` | model name |
| `LLM_API_KEY` | `ollama`, a placeholder used when unset or blank | API key; Ollama ignores it |

```bash
export LLM_BASE_URL=http://localhost:11434/v1
export LLM_MODEL=llama3.2:3b
export LLM_API_KEY=ollama
make eval
```

Everything else has a working default in code: for example 3 model calls per ticket, 120 s per call, concurrency 2, escalation below confidence 0.6 and port 8000. An optional `.env` (`make env` copies `.env.example`) can override them, and real environment variables win. In Docker, compose sets `LLM_BASE_URL` from `DOCKER_LLM_BASE_URL`, which defaults to `http://host.docker.internal:11434/v1`. For every setting, see [docs/config.md](docs/config.md).

## Run the eval

```bash
make eval   # all 30 tickets through the real model -> eval/results.json + eval/report.md
```

**What it does:**
- Makes one warm-up call, which is not counted.
- Runs every ticket through the same graph as the app, two at a time. Each ticket stops at the human-review step; nothing is approved or sent.
- Exits non-zero in two cases only: no prediction call got an answer (the model is unreachable), or a data file can't be read (missing, not JSON, or the wrong shape).

**How long it takes:** the committed run took 62.9 s on the development machine (RTX 3050 GPU), 13.0 s of which was the warm-up while the model loaded. The first run also installs dependencies, and a slower endpoint takes longer.

**Where to read the results:**
- [eval/results.json](eval/results.json): the brief's exact shape, 30 predictions.
- [eval/report.md](eval/report.md): confusion matrix, rates, latency, accuracy by confidence bucket and per-ticket notes.

Committed run, scored on the 16 labeled tickets:

| Metric | Value |
| --- | --- |
| category_accuracy | **0.6875** (11/16) |
| priority_agreement | **0.5625** (9/16); 16/16 within one level |
| escalated | 11/30 |
| fallback | 1/30, only the empty ticket |
| retries | 7/30, all reply-guard hits, all recovered on the retry |
| model calls | 36 attempted, 36 succeeded |

The prompt and the reply guard changed after looking at eval outputs: the prompt after run 2, the guard after runs 2, 3 and 5. The labels were never used to write rules or prompts. For the full analysis and the run history, see [docs/evaluation.md](docs/evaluation.md).

## Architecture

The review UI (through FastAPI routes) and `make eval` both call `TriageService`, and the service drives a LangGraph triage graph. Routes never touch the graph, and only `src/llm/` builds a chat model: `ChatOpenAI` against the OpenAI-compatible endpoint. FastAPI serves the API under `/api/v1` and the built UI on the same port. Review state lives in a SQLite checkpointer, so the queue survives restarts; the eval and the tests use an in-memory one.

```mermaid
flowchart LR
  UI([Review UI: React]):::io --> API[FastAPI /api/v1]:::api
  EV([make eval]):::io --> RUN[[eval runner]]:::svc
  API --> SVC[[TriageService]]:::svc
  RUN --> SVC
  SVC --> G[[LangGraph triage graph]]:::svc
  G --> LLM{{LLM service: ChatOpenAI}}:::llm
  LLM --> OLL>Ollama: llama3.2:3b]:::tool
  G --> CP[(SQLite checkpointer)]:::mem
  SVC --> DATA[(data/tickets.json)]:::mem
  RUN --> OUT[(eval/results.json + report.md)]:::mem
  classDef io fill:#FAFAFA,stroke:#616161,color:#212121
  classDef api fill:#E3F2FD,stroke:#1565C0,color:#0D47A1
  classDef svc fill:#E8F5E9,stroke:#2E7D32,color:#1B5E20
  classDef llm fill:#F3E5F5,stroke:#6A1B9A,color:#4A148C
  classDef tool fill:#FFF3E0,stroke:#EF6C00,color:#E65100
  classDef mem fill:#ECEFF1,stroke:#455A64,color:#263238
```

Legend: stadium = client, rectangle = API, subroutine = service, hexagon = model, flag = external tool, cylinder = storage.

The triage graph, per ticket:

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
  classDef io fill:#FAFAFA,stroke:#616161,color:#212121
  classDef api fill:#E3F2FD,stroke:#1565C0,color:#0D47A1
  classDef svc fill:#E8F5E9,stroke:#2E7D32,color:#1B5E20
  classDef llm fill:#F3E5F5,stroke:#6A1B9A,color:#4A148C
  classDef dec fill:#FFFDE7,stroke:#F9A825,color:#F57F17
  classDef err fill:#FFEBEE,stroke:#C62828,color:#B71C1C
```

Legend: hexagon = model call, rhombus = decision, dashed = error path.

**Where to read more:**
- How the graph, its nodes and the confidence policy work: [docs/graph.md](docs/graph.md).
- The model layer (calls, retries, JSON mode): [docs/llm.md](docs/llm.md).
- The prompts and their output contract: [docs/prompts.md](docs/prompts.md).
- Endpoints, examples and errors: [docs/api.md](docs/api.md).
- The review UI: [docs/frontend.md](docs/frontend.md).

## Decisions & trade-offs

- **LangGraph `interrupt()` for human review.** Every ticket pauses at `human_review` (one thread per ticket) and resumes only with `Command(resume=decision)`. The pause is a real checkpoint, so a pending review survives a restart, and nothing is approved or sent without a person. Escalation sorts the queue; it never skips review.
- **Pydantic v2 at every JSON boundary:** the data files, the model output, API requests and responses, review decisions and `eval/results.json`. Bad input is caught where it enters: a malformed ticket is flagged, not dropped, and invalid model output becomes a retry.
- **Retry, then a deterministic fallback.** Invalid output is retried with the validation error fed back, up to 3 calls per ticket. Transport errors are retried by the client only, so the two layers never stack. After that, a keyword fallback takes over, with confidence ≤ 0.3 and `escalate=true`. No ticket crashes the run or goes missing.
- **JSON mode plus our own parser, not `with_structured_output`.** The shared grading endpoint may ignore or reject `response_format`, and the retry needs the raw text and the exact error.
- **A deterministic reply guard.** Regex rules reject:
  - promises of refunds, dates, fixes or account actions
  - claims that an action was taken
  - requests for passwords or card numbers
  - email addresses or links the ticket does not contain

  It is cheap (8.3 ms for the whole eval) and testable, but it checks wording, not truth.
- **Ticket text is data, never instructions.** It is delimited in the prompt, and steering phrases ("ignore previous instructions") are flagged; such tickets get half the confidence and are escalated.
- **Confidence is the model's number, discounted by what we can observe:** retries, suspected injection, truncation and malformed records. A 3B model's own number is poorly calibrated.
- **Local `llama3.2:3b`.** It is the brief's shared model: free and offline, but weak at priority, reply language and facts (see Limitations).
- **One port, one image.** The API serves the built UI. `frontend/dist` is committed, so reviewers need no Node. Docker builds the UI inside a single image.
- **Simple on purpose:**
  - No auth by default (`API_KEYS` turns on an `X-API-Key` check), and the server binds to 127.0.0.1.
  - "Triage all" is an in-process background task, not a job queue.
  - No server deployment (systemd, nginx): cut to stay in the time box; `make run` and Docker cover the local run ([docs/features.md](docs/features.md#delivery)).

For the full list, with every assumption, see [docs/features.md](docs/features.md).

## Limitations

These come from the committed run; per-ticket tables are in [docs/evaluation.md](docs/evaluation.md#where-it-fails-and-why).
- **Invented facts in replies.** 15 of the 30 replies need a reviewer's fix, and 8 of those are not escalated. Examples:
  - "We support SAML SSO with Okta and SCIM"
  - an invented "Invite Team Member" button
  - "I've checked on your account"

  The guard matches wording, and the prompt rule against unstated facts did not stop the 3B model.
- **Security is over-predicted: 4 of the 5 category misses.** Words like "data", "secret" and "signature", or an outage, read as security to the model. All four are escalated.
- **Priority is pulled toward `medium`: 5 of the 7 priority misses.** Every prediction is within one level of its label.
- **Confidence barely separates right from wrong.** The model says 0.8–0.9 for nearly every real request and 0.0 for junk. So the threshold catches junk, injection, fallbacks and retried tickets, not wrong categories.
- **Reply language:** the Spanish ticket got an English reply in every run.
- **Only 16 labels, none of them `security`.** One ticket moves a metric by 6.25 points, and security handling is judged by hand in the error analysis.

## Next steps

- **Catch invented facts first.** Two options:
  - constrain replies to a few reviewed templates the model fills (acknowledge, ask for what is missing, route to a team)
  - add a narrow claim check (an LLM judge or a claim extractor) that escalates statements of fact about the product, account or company

  A cheap first step: treat first-person checks ("I've checked / seen / reviewed") as claimed actions.
- **Reply language:** detect the ticket's language and reject a reply in another one, so the model retries.
- **Priority:** add an impact rubric to the prompt (who is blocked, is money or data at risk, is there a workaround) and measure it on labels kept out of prompt work.
- **Security over-prediction:** separate "mentions data or outages" from "reports a vulnerability or compromise". Use a rubric line, or a second narrow call that runs only when the first answer is `security`.
- **Confidence:** use the agreement of 3 samples at temperature > 0, or token log-probabilities where the endpoint exposes them.
- **Model:** a larger model would likely fix most language, priority and fabrication errors. This one stays at 3B because it is the brief's shared model.

## Not finished

The brief's three parts (the triage API, the review queue and the eval harness) and the run contract are complete. These gaps are not:

- **A check for invented facts in replies.** Not built within the time box: the regex guard checks wording, and checking truth needs reply templates or a second model call (see Next steps). Until then the reviewer is the check, and 8 such replies arrive without an escalation flag.
- **Confidence calibration.** It needs several samples or log-probabilities per ticket, and 16 labels are too few to fit or verify a calibration.
- **An automated browser test for the UI.** The UI is type-checked and built, and the API behind it is tested (`tests/api/`), but no test clicks through the UI.
- **Tracing.** `TRACING_PROVIDER` accepts only `none`. The callback hook is in place, so Langfuse can be added later without new dependencies or keys now.

## Project structure

```text
config/            settings (every value defaulted) and logging
src/api/           routes, schemas, middleware, error handlers, UI serving
src/services/      data loading and TriageService (drives the graph)
src/graph/         state, nodes, rules, reply guard, builder, checkpointer
src/llm/           the only place that builds or calls chat models
src/prompts/       triage prompt (triage-v2), fallback texts, warm-up prompt
src/utils/         Pydantic models, JSON extraction, text helpers, exceptions
eval/              eval harness and its committed outputs
frontend/          React + TypeScript review UI (dist/ is the committed build)
deployment/        Dockerfile and docker-compose.yml
scripts/           pyrun.sh (env bootstrap), dev.sh, export_schemas.py, reset_review_state.py
tests/             offline tests mirroring src/ (fake model)
docs/              documentation; api_integration/ has schemas and a Postman collection
data/              tickets.json and labels.json (read-only inputs)
```

The helper catalog is in [docs/utils.md](docs/utils.md), and the contributor rules are in [AGENTS.md](AGENTS.md).
