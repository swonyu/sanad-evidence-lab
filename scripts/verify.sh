#!/bin/sh
set -eu
cd "$(dirname "$0")/.."

# Check the shipped files before a test or a fresh run can replace the evidence.
python3 -B - <<'PY'
from sanad.engine import EvidenceEngine
from sanad.evaluate import load_report
from sanad.experiment_validation import read_json
from sanad.experiments import EXPERIMENT_IMPLEMENTATION_FINGERPRINT, GATES, REPORT, check_regression

try:
    load_report(EvidenceEngine())
    _, report = read_json(REPORT)
    if report.get('implementation_sha256') != EXPERIMENT_IMPLEMENTATION_FINGERPRINT:
        raise ValueError('Saved experiment report is stale')
    _, baseline = read_json(GATES)
    gate = check_regression(report, baseline)
    if not gate['passed'] or gate != report.get('regression_gate'):
        raise ValueError('Saved experiment results failed the regression check')
except (OSError, ValueError, KeyError, TypeError) as error:
    raise SystemExit(f'{error}. See docs/EXPERIMENTS.md to refresh both reports.') from error
print('Saved evaluation and experiment reports verified.')
PY

python3 -m compileall -q sanad tests data
python3 -m unittest discover -s tests -v
# The experiment runner also evaluates both methods in memory.
report=$(mktemp "${TMPDIR:-/tmp}/sanad-experiments.XXXXXXXX")
trap 'rm -f "$report"' EXIT
python3 -m sanad.experiments --check --output "$report"
if command -v node >/dev/null 2>&1; then node --check sanad/static/app.js; fi
if [ -x .venv/bin/ruff ]; then .venv/bin/ruff check .; fi
printf '\nCore verification passed. Browser, live-model and deployment checks are separate.\n'
