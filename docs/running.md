# Running

## Locally

```bash
make run    # build the UI (if npm exists), then serve API + UI on http://127.0.0.1:8000
make dev    # API with auto-reload + Vite dev server on :5173 (Ctrl+C stops both)
make eval   # triage all 30 tickets with the real model -> eval/results.json, eval/report.md
make test   # offline test suite (fake model, no network)
make check  # ruff lint + format check + tests
make reset  # delete the saved review queue (stop the server first)
```

- **Booting makes no model calls.** Every seeded ticket starts as `new`. Triage one ticket from the UI, or use "Triage all".
- **The review queue lives in `files/checkpoints.sqlite`** (`GRAPH_MEMORY_BACKEND=sqlite`), so decisions and triages survive a restart. To start fresh, stop the server and run `make reset`. It deletes that file (and its `-wal` / `-shm` files) and nothing else, and the next start seeds every ticket as `new` again. `make eval` never uses this file.
- **Logs** go to the console and `files/logs/app.log` as `timestamp | level | module | request_id | message`. Above DEBUG they never contain prompts or ticket text.

## The eval

`make eval` needs nothing but a reachable model. On the grading machine only `LLM_BASE_URL`, `LLM_MODEL` and `LLM_API_KEY` are set, and every other setting has a default.

**What it does:**
1. Installs what it needs.
2. Makes one warm-up call (not counted).
3. Triages all 30 tickets: two at a time, through the same graph as the app, each stopping at the review step.
4. Writes `eval/results.json` (the brief's exact shape, validated) and `eval/report.md`.

**Exit code:**
- Non-zero only when no prediction call got a completion back (the model is unreachable), or when `data/tickets.json` or `data/labels.json` can't be read (missing, not JSON, or the wrong shape).
- If every ticket fell back although the model answered, it exits 0 with a WARNING in the log and at the top of the report.

The committed run took 62.9 s on a GPU (RTX 3050): 49.0 s for the 30 tickets plus a 13.0 s warm-up. A fully cold local model can take up to about 100 s to load; the warm-up call absorbs that.

## Docker

```bash
make docker-up     # build and start the API + UI container on :8000
make docker-logs
make docker-down
```

The container uses the host's Ollama at `host.docker.internal`. See [deployment.md](deployment.md).

## Troubleshooting

| Symptom | Cause |
| --- | --- |
| The first eval calls are slow | The model is loading. The warm-up call has a 300 s timeout for exactly this. |
| `make eval` exits non-zero: "no model call succeeded" | `LLM_BASE_URL` is not reachable, or does not serve `LLM_MODEL`. Check `curl $LLM_BASE_URL/models`. |
| `/` says the UI is not built | `frontend/dist` is missing (it is committed, so it was deleted). Restore it with `git checkout -- frontend/dist` or rebuild it with `make frontend-build`, then restart. |
| Port 8000 is busy | Set `PORT=8010` in the environment or in `.env`. |
