"""Opt-in real local-model smoke probes; never part of the offline test suite."""
import argparse
import json
from datetime import UTC, datetime

from .engine import EvidenceEngine, model_status
from .retrieval import ROOT

PROBES = [
    ('How soon should I report a lost company device?', 'evidence_found'),
    ('What is the reimbursement rate for hotels in Dubai?', 'abstained'),
    ('What is the tax rate on supplier invoices?', 'abstained'),
    ('كم يوم إجازة سنوية نستحق؟', 'abstained'),
    ('Who is the current IT support manager?', 'abstained'),
    ('How many hours of learning time per month?', 'evidence_found'),
]


def main():
    parser = argparse.ArgumentParser(description='Run explicit smoke probes against existing local Ollama weights')
    parser.add_argument('--local-model', action='store_true', help='Allow these six synthetic prompts to use the already-running local model')
    args = parser.parse_args()
    if not args.local_model:
        parser.error('Use --local-model to opt into the six local inference calls. No models are downloaded.')
    status = model_status()
    if not status['available']:
        raise SystemExit(status.get('reason') or 'No eligible local model is available')
    engine, rows = EvidenceEngine(), []
    started = datetime.now(UTC).isoformat()
    for question, expected in PROBES:
        result = engine.query(question, generate=True)
        result['diagnostic_expected_status'] = expected
        result['diagnostic_status_matches'] = result['status'] == expected and result['generation']['used']
        rows.append(result)
        report = {'created_at': started, 'model_discovery': status, 'note': 'Six selected synthetic diagnostic examples after review. Not a held-out benchmark or model accuracy. Model support decisions are self-reported; complete source paragraph provenance is checked independently.', 'results': rows}
        artifacts = ROOT/'artifacts'
        artifacts.mkdir(exist_ok=True)
        (artifacts/'local-model-diagnostics.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n')
        if len(rows) == 1:
            (artifacts/'local-model-smoke.json').write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n')
        print(json.dumps({'question':question, 'status':result['status'], 'model_used':result['generation']['used'], 'expected_status':expected, 'check_passed':result['diagnostic_status_matches'], 'latency_ms':result['trace']['latency_ms']}, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
