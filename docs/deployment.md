# Deployment

The app runs locally only: `make run` comes first (it is what the graders use), and Docker is the other option. There are no server deployment files. None of these steps installs, pulls or starts a model.

## Docker

```bash
make docker-build   # docker compose -f deployment/docker-compose.yml build
make docker-up      # ... up -d --build  -> http://127.0.0.1:8000 (API + UI)
make docker-ps | docker-logs | docker-down
```

**Image** (`deployment/Dockerfile`):
- multi-stage: a Node stage builds the UI, and a `python:3.12-slim` stage gets uv from the pinned `ghcr.io/astral-sh/uv:0.13.0` image and runs `uv sync --frozen --no-dev`
- the app runs as a non-root user
- `HEALTHCHECK` on `/health` through stdlib `urllib`
- `CMD python -m src.app`
- no secrets are baked in

**Compose** (`deployment/docker-compose.yml`):
- One `api` service serves API and UI on `${PORT:-8000}`, published on the host's 127.0.0.1 only, like `make run`, because the demo has no auth. There is no separate frontend container, because the API serves the build.
- `.env` is used when present (`required: false`).
- A named volume `app-files` holds `/app/files` (review-state SQLite and logs). A bind mount would break on Linux, where the non-root container user cannot write to a directory owned by the cloning user.
- The model is reached at `http://host.docker.internal:11434/v1`, through `extra_hosts: host.docker.internal:host-gateway`. Override it with `DOCKER_LLM_BASE_URL`. A host-side `LLM_BASE_URL=http://localhost...` would point at the container itself, so compose does not pass it through.
- **On a Linux host**, Ollama must listen on more than loopback for the container to reach it. Set this on the host, outside this project:

  ```bash
  sudo systemctl edit ollama   # add: [Service] Environment="OLLAMA_HOST=0.0.0.0"
  sudo systemctl restart ollama
  ```

  Docker Desktop on Windows and macOS reaches a localhost-bound Ollama without this.
