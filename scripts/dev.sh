#!/bin/sh
# Hot-reload the API (uvicorn reload) and the review UI (Vite dev server) together.
# Ctrl+C stops both. Without npm, only the API starts.
set -eu
cd "$(dirname "$0")/.."

if ! command -v npm >/dev/null 2>&1; then
  echo "dev: npm not found, starting the API only" >&2
  RELOAD=true exec sh scripts/pyrun.sh python -m src.app
fi

if [ ! -d frontend/node_modules ]; then
  (cd frontend && npm ci --no-audit --no-fund)
fi

trap 'trap - INT TERM EXIT; kill 0' INT TERM EXIT
(cd frontend && npm run dev) &
RELOAD=true sh scripts/pyrun.sh python -m src.app &
wait
