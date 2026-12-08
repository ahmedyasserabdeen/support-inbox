# support-inbox-assistant: run `make help` for the targets.
# GNU make with POSIX sh recipes (Linux, macOS, Windows with Git for Windows).
# Python commands go through scripts/pyrun.sh: uv when available (installed once if missing),
# otherwise a venv + pip fallback. Nothing here installs, pulls or starts a model.

# On Windows, GNU make silently runs recipes with cmd.exe when sh.exe is not on PATH, which is
# the norm in PowerShell and cmd (they only get Git\cmd). Put Git for Windows' sh first so
# make works from any terminal, and stop with a clear message when no sh can be found.
ifeq ($(OS),Windows_NT)
export PATH := $(ProgramW6432)\Git\usr\bin;$(ProgramFiles)\Git\usr\bin;$(LOCALAPPDATA)\Programs\Git\usr\bin;$(PATH)
SHELL := sh.exe
ifeq ($(shell echo $$0),$$0)
$(error make needs a POSIX sh: install Git for Windows, or run make from Git Bash)
endif
endif

# Optional local overrides. A missing .env is fine and values are NOT exported to commands:
# the app reads .env itself, and real environment variables win.
-include .env

PYRUN := sh scripts/pyrun.sh
COMPOSE := docker compose -f deployment/docker-compose.yml

.DEFAULT_GOAL := help

.PHONY: help install env export-reqs schemas run dev test lint format check eval reset \
	frontend-install frontend-build frontend-dev \
	docker-build docker-up docker-down docker-logs docker-ps

help: ## List the available targets
	@echo "Usage: make <target>"
	@awk 'BEGIN {FS = ":.*## "} /^[a-zA-Z0-9_-]+:.*## / {printf "  %-18s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

# --- Setup -------------------------------------------------------------------------------

install: ## Create the Python environment (uv, or venv + pip fallback)
	@$(PYRUN) --dev python -c "import fastapi, langgraph; print('environment ready')"

env: ## Create .env from .env.example (an existing .env is left as is)
	@if [ -f .env ]; then echo ".env already exists, left unchanged"; else cp .env.example .env && echo "created .env from .env.example"; fi

export-reqs: ## Regenerate requirements.txt and requirements-dev.txt from uv.lock
	uv export --quiet --frozen --no-dev --no-hashes --no-header -o requirements.txt
	uv export --quiet --frozen --no-hashes --no-header -o requirements-dev.txt

schemas: ## Regenerate docs/api_integration/schemas from the Pydantic models
	@$(PYRUN) python scripts/export_schemas.py

# --- Dev ---------------------------------------------------------------------------------

run: ## Build the review UI (when npm exists) and serve API + UI on PORT (default 8000)
	@if command -v npm >/dev/null 2>&1; then \
		$(MAKE) --no-print-directory frontend-build || echo "run: UI build failed, serving frontend/dist as it is"; \
	else \
		echo "run: npm not found, serving the prebuilt UI in frontend/dist"; \
	fi
	@$(PYRUN) python -m src.app

dev: ## Hot-reload the API and the review UI together (Ctrl+C stops both)
	@sh scripts/dev.sh

test: ## Run the offline test suite (no model, no network)
	@$(PYRUN) --dev python -m pytest -q

lint: ## Lint with ruff
	@$(PYRUN) --dev python -m ruff check .

format: ## Format with ruff
	@$(PYRUN) --dev python -m ruff format .

check: ## Lint, format check and tests
	@$(PYRUN) --dev python -m ruff check .
	@$(PYRUN) --dev python -m ruff format --check .
	@$(PYRUN) --dev python -m pytest -q

eval: ## Triage all 30 tickets with the real model; writes eval/results.json and eval/report.md
	@$(PYRUN) python -m eval

reset: ## Delete the saved review queue (stop the server first); the next start seeds all as new
	@$(PYRUN) python scripts/reset_review_state.py

# --- Frontend ----------------------------------------------------------------------------

frontend-install: ## Install the UI dependencies (npm ci, only when the lockfile changed)
	@cd frontend && if [ -f node_modules/.package-lock.json ] && [ node_modules/.package-lock.json -nt package-lock.json ]; then \
		echo "frontend dependencies are up to date"; \
	else \
		npm ci --no-audit --no-fund; \
	fi

frontend-build: frontend-install ## Type-check and build the UI into frontend/dist
	@cd frontend && npm run build

frontend-dev: frontend-install ## Run the Vite dev server (proxies /api to :8000)
	@cd frontend && npm run dev

# --- Docker ------------------------------------------------------------------------------

docker-build: ## Build the image (UI built inside, served by the API)
	$(COMPOSE) build

docker-up: ## Start the container (API + UI) on PORT, talking to the host's Ollama
	$(COMPOSE) up -d --build

docker-down: ## Stop and remove the container
	$(COMPOSE) down

docker-logs: ## Follow the container logs
	$(COMPOSE) logs -f

docker-ps: ## Show the container status
	$(COMPOSE) ps
