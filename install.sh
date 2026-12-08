#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

echo "========================================"
echo "       EVO AI - macOS Local Setup"
echo "========================================"

if [[ "$(uname -s)" != "Darwin" || "$(uname -m)" != "arm64" ]]; then
  echo "[ERROR] EVO AI requires an Apple Silicon Mac (M1/M2/M3/M4, macOS 14+)."
  exit 1
fi

find_python() {
  local candidates=(
    "${EVO_PYTHON:-}"
    "$(command -v python3.13 2>/dev/null || true)"
    "$(command -v python3.12 2>/dev/null || true)"
    "$(command -v python3.11 2>/dev/null || true)"
    "/opt/homebrew/bin/python3"
    "/opt/homebrew/bin/python3.13"
    "/opt/homebrew/bin/python3.12"
    "/opt/homebrew/bin/python3.11"
    "/opt/anaconda3/bin/python3"
    "$(command -v python3 2>/dev/null || true)"
  )
  for py in "${candidates[@]}"; do
    [[ -n "$py" && -x "$py" ]] || continue
    if "$py" -c 'import sys, platform; raise SystemExit(0 if (sys.version_info >= (3, 11) and platform.machine() == "arm64") else 1)' 2>/dev/null; then
      echo "$py"
      return 0
    fi
  done
  return 1
}

VENV_DIR="${EVO_VENV_DIR:-$ROOT_DIR/.venv}"

if [[ ! -x "$VENV_DIR/bin/python" ]]; then
  if PYTHON_BIN="$(find_python)"; then
    echo "[1/4] Creating virtual environment using $PYTHON_BIN..."
    "$PYTHON_BIN" -m venv "$VENV_DIR"
  elif command -v uv >/dev/null 2>&1; then
    echo "[1/4] Creating virtual environment with uv (Python 3.12 arm64)..."
    uv venv --python 3.12 "$VENV_DIR"
  else
    echo "[ERROR] Python 3.11+ (Apple Silicon arm64) was not found."
    echo "Install it in one step via Homebrew:"
    echo "  brew install python@3.12"
    echo "or install uv (https://docs.astral.sh/uv/) and re-run this script."
    exit 1
  fi
fi

STAMP_FILE="$VENV_DIR/.evo_deps_sha"
REQ_SHA="$(shasum -a 256 "$ROOT_DIR/requirements.txt" | awk '{print $1}')"

if [[ ! -f "$STAMP_FILE" ]] || [[ "$(cat "$STAMP_FILE" 2>/dev/null || true)" != "$REQ_SHA" ]]; then
  echo "[2/4] Installing EVO AI dependencies..."
  "$VENV_DIR/bin/python" -m pip install --upgrade pip
  "$VENV_DIR/bin/python" -m pip install -r "$ROOT_DIR/requirements.txt"
  echo "$REQ_SHA" > "$STAMP_FILE"
else
  echo "[2/4] Dependencies already up to date."
fi

echo "[3/4] Checking local ONNX models & voice profile..."
"$VENV_DIR/bin/python" -m src.app --setup-only

echo "[4/4] Starting EVO AI..."
exec "$VENV_DIR/bin/python" -m src.app "$@"
