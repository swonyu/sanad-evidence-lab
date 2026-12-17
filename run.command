#!/bin/zsh
set -e
cd "$(dirname "$0")"
PYTHON_BIN="${PYTHON_BIN:-python3}"
"$PYTHON_BIN" -m sanad.server --port "${SANAD_PORT:-8767}"
