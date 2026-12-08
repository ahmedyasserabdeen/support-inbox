# Installation

## Prerequisites

| Tool | Needed for | Notes |
| --- | --- | --- |
| GNU make + a POSIX `sh` | every command | On Linux and macOS it is there already. On Windows install GNU Make (e.g. `winget install ezwinports.make`) and Git for Windows; the Makefile finds Git's `sh`, so it runs from PowerShell, cmd or Git Bash. |
| Python 3.10+ **or** [uv](https://docs.astral.sh/uv/) | the app, tests, eval | uv is preferred; see below. |
| Ollama with `llama3.2:3b` | triage and `make eval` | Set it up once, by hand: `ollama pull llama3.2:3b`. The app never pulls models. |
| Node.js 20.19+ / 22.12+ with npm | rebuilding the review UI (optional) | The UI ships prebuilt in `frontend/dist`, so without Node `make run` serves it as it is. With npm, `make run` rebuilds it first. |
| Docker | `make docker-up` (optional) | |

## Python environment

Every Python command runs through `scripts/pyrun.sh`:

1. If `uv` is on PATH or in `~/.local/bin`, the command runs as `uv run --frozen ...`, against `uv.lock`. uv downloads Python 3.12 itself (`.python-version`) when it is missing.
2. If uv is missing, the official installer for uv 0.13.0 runs once (curl or wget). It installs into `~/.local/bin` without changing your shell profile.
3. If that fails too, a plain venv: `python3 -m venv .venv` plus `pip install -r requirements.txt` (or `requirements-dev.txt` for tests). The command then runs with the venv's own python. On Debian or Ubuntu this path needs `python3-venv`.

`PYRUN_MODE=venv` forces step 3, and `PYRUN_MODE=uv` requires uv.

```bash
make install   # create the environment and check the imports
make env       # optional: copy .env.example to .env (an existing .env is kept)
```

`requirements.txt` and `requirements-dev.txt` are generated from `uv.lock` with `make export-reqs`. Never edit them by hand.
