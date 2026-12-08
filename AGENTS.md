# AGENTS.md: working on support-inbox-assistant

First-pass triage of support messages: FastAPI + LangGraph (human-in-the-loop) + a local `llama3.2:3b`, a React review UI, and an eval harness. Read `README.md` and `docs/features.md` (Assumptions) first.

## Layers (imports point downward only)

| Layer | May import | Must never |
| --- | --- | --- |
| `src/api/routes`, `src/api/schemas` | services (via `Depends`), schemas, utils | call `src/llm` or `src/graph`; hold business logic |
| `src/services/` | graph, llm, prompts, config, utils | import FastAPI or `src/api` |
| `src/graph/` | llm, prompts, config, utils | import services or api |
| `src/llm/` | config, utils | import prompts, graph, services |
| `src/prompts/` | utils | import any other layer |
| `config/`, `src/utils/` | stdlib and third-party only | import other `src` layers |

`src/app.py`, `src/api/deps.py` and `eval/runner.py` are the composition roots: the only places that build the LLM service, the graph and the services.

## Key commands

```bash
make check      # ruff lint + format check + tests (offline, fake model)
make test       # tests only
make eval       # real model: all 30 tickets -> eval/results.json + eval/report.md
make run        # API + review UI on :8000 (builds the UI when npm exists)
make schemas    # regenerate docs/api_integration/schemas after changing models
```

## Never

- Install, pull or start a model in code, the Makefile, Docker or scripts (`ollama pull` is a one-time manual step).
- Edit, invent or "clean" `data/tickets.json` or `data/labels.json`.
- Tune rules, keywords, prompts or few-shot examples on labeled tickets. Disclose any prompt change made after looking at eval results in `docs/evaluation.md`.
- Auto-approve or send anything: every ticket stops at the `human_review` interrupt.
- Trust model output: parse it with `extract_json_object`, then validate it with Pydantic, then run the reply guard.
- Put prompt text outside `src/prompts/`, or build a chat model outside `src/llm/`.
- Print, log or commit secrets (`.env` is ignored), or log prompts or ticket text above DEBUG.
- Make tests depend on the network or a real key.

## Adding a feature

1. **Schema:** Pydantic models in `src/utils/models.py` (domain) or `src/api/schemas/` (HTTP), with `extra="forbid"` and bounded strings. Then run `make schemas`.
2. **Prompt** (if the model is involved): `src/prompts/<name>.py`, with a `PROMPT_VERSION` bump and an output contract.
3. **Service:** the use case in `src/services/`, framework-free, raising errors from `src/utils/exceptions.py`.
4. **Route:** a thin route in `src/api/routes/`, with `response_model` and the error `responses`.
5. **Tests:** mirror `src/`, and use `tests/fakes.py` (`ScriptedChatModel`) for any model behaviour.
6. **Docs:** update `docs/*.md`, `docs/api_integration/collections/collection.json`, and the settings in `.env.example` plus `docs/config.md`, where the env parity test applies.
