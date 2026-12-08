#!/bin/sh
# Run a command inside the project's Python environment (POSIX sh: Linux, macOS, Git for Windows).
#
#   sh scripts/pyrun.sh python -m eval            runtime dependencies
#   sh scripts/pyrun.sh --dev python -m pytest    runtime + dev dependencies
#
# 1. uv on PATH (or in ~/.local/bin): `uv run --frozen <command>` against uv.lock.
# 2. No uv: install it once with the official installer (curl or wget), then as in 1.
# 3. Still no uv: a plain venv + `pip install -r requirements*.txt`, and the command runs with
#    the venv's own python (never `uv run`).
#
# PYRUN_MODE=venv forces step 3, PYRUN_MODE=uv requires uv. PYRUN_VENV sets the venv directory
# for step 3 (default .venv). This script never installs or starts a model server.
set -eu

UV_VERSION="0.13.0"
MIN_PYTHON="3.10"

cd "$(dirname "$0")/.."

dev=0
if [ "${1:-}" = "--dev" ]; then
  dev=1
  shift
fi
if [ "$#" -eq 0 ]; then
  echo "usage: sh scripts/pyrun.sh [--dev] python ..." >&2
  exit 2
fi

find_uv() {
  if command -v uv >/dev/null 2>&1; then
    command -v uv
    return 0
  fi
  for candidate in "${HOME:-}/.local/bin/uv" "${HOME:-}/.cargo/bin/uv"; do
    if [ -x "$candidate" ]; then
      echo "$candidate"
      return 0
    fi
  done
  return 1
}

install_uv() {
  url="https://astral.sh/uv/${UV_VERSION}/install.sh"
  echo "pyrun: uv not found, installing uv ${UV_VERSION} from ${url}" >&2
  if command -v curl >/dev/null 2>&1; then
    curl -LsSf "$url" | env UV_NO_MODIFY_PATH=1 sh >&2
  elif command -v wget >/dev/null 2>&1; then
    wget -qO- "$url" | env UV_NO_MODIFY_PATH=1 sh >&2
  else
    echo "pyrun: neither curl nor wget is available to install uv" >&2
    return 1
  fi
}

mode="${PYRUN_MODE:-auto}"
uv_bin=""
if [ "$mode" != "venv" ]; then
  uv_bin="$(find_uv || true)"
  if [ -z "$uv_bin" ]; then
    install_uv || true
    uv_bin="$(find_uv || true)"
  fi
  if [ -z "$uv_bin" ] && [ "$mode" = "uv" ]; then
    echo "pyrun: PYRUN_MODE=uv but uv is not available" >&2
    exit 1
  fi
fi

if [ -n "$uv_bin" ]; then
  exec "$uv_bin" run --frozen "$@"
fi

# --- Fallback: plain venv + pip, then the venv's own python ---
echo "pyrun: using a venv + pip fallback (no uv)" >&2
base_python=""
for candidate in python3 python; do
  if command -v "$candidate" >/dev/null 2>&1 \
    && "$candidate" -c "import sys; sys.exit(0 if sys.version_info >= (${MIN_PYTHON%%.*}, ${MIN_PYTHON#*.}) else 1)" 2>/dev/null; then
    base_python="$candidate"
    break
  fi
done
if [ -z "$base_python" ]; then
  echo "pyrun: need uv or Python >= ${MIN_PYTHON}" >&2
  exit 1
fi

venv_dir="${PYRUN_VENV:-.venv}"
venv_python() {
  if [ -x "$venv_dir/bin/python" ]; then
    echo "$venv_dir/bin/python"
  elif [ -x "$venv_dir/Scripts/python.exe" ]; then
    echo "$venv_dir/Scripts/python.exe"
  else
    return 1
  fi
}

vpy="$(venv_python || true)"
if [ -z "$vpy" ] || ! "$vpy" -m pip --version >/dev/null 2>&1; then
  echo "pyrun: creating $venv_dir with $base_python" >&2
  "$base_python" -m venv "$venv_dir" || {
    echo "pyrun: 'python -m venv' failed (on Debian/Ubuntu: apt install python3-venv)" >&2
    exit 1
  }
  vpy="$(venv_python)"
fi

requirements="requirements.txt"
if [ "$dev" -eq 1 ]; then
  requirements="requirements-dev.txt"
fi
stamp="$venv_dir/.pyrun-$(basename "$requirements" .txt).stamp"
if [ ! -f "$stamp" ] || [ "$requirements" -nt "$stamp" ]; then
  echo "pyrun: installing $requirements" >&2
  "$vpy" -m pip install --disable-pip-version-check --quiet -r "$requirements"
  touch "$stamp"
fi

PATH="$(dirname "$vpy"):$PATH"
export PATH
if [ "$1" = "python" ]; then
  shift
  exec "$vpy" "$@"
fi
exec "$@"
