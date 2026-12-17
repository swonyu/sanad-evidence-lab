#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
python3 -m compileall -q sanad tests data
python3 -m unittest discover -s tests -v
python3 -m sanad.evaluate
python3 -m sanad.experiments --check
if command -v node >/dev/null 2>&1; then node --check sanad/static/app.js; fi
if [ -x .venv/bin/ruff ]; then .venv/bin/ruff check .; fi
printf '\nCore verification passed. Browser, live-model and deployment checks are separate.\n'
