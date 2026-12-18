"""Reproducible, small synthetic regression evaluation. Never claims real-world accuracy."""
from __future__ import annotations

import hashlib
import json
import os
import platform
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from .engine import EvidenceEngine
from .experiment_validation import fixture_snapshot
from .report_validation import nearest_rank, outcome, summarize, validate_report
from .retrieval import ROOT
from .validation import strict_json_loads

REPORT = ROOT / 'artifacts' / 'evaluation.json'


def implementation_fingerprint() -> str:
    digest = hashlib.sha256()
    for filename in ['engine.py', 'details.py', 'quantities.py', 'requirements.py', 'vocabulary.py', 'retrieval.py', 'text.py', 'evaluate.py', 'validation.py', 'experiment_validation.py', 'report_validation.py']:
        digest.update(filename.encode())
        digest.update((ROOT / 'sanad' / filename).read_bytes())
    return digest.hexdigest()


IMPLEMENTATION_FINGERPRINT = implementation_fingerprint()


class SourcesChangedError(ValueError):
    """The running implementation/index no longer matches source files."""


def assert_current_sources(engine: EvidenceEngine) -> None:
    corpus_path = getattr(engine.index, 'source_path', ROOT / 'data' / 'corpus.json')
    if hashlib.sha256(corpus_path.read_bytes()).hexdigest() != engine.index.fingerprint or implementation_fingerprint() != IMPLEMENTATION_FINGERPRINT:
        raise SourcesChangedError('Source files changed after startup; restart the server before evaluating')


def load_report(engine: EvidenceEngine, path: Path | None = None) -> dict:
    source = path or REPORT
    if source.stat().st_size > 5_000_000:
        raise ValueError('Saved evaluation exceeds the report limit')
    with source.open('rb') as stream:
        raw = stream.read(5_000_001)
    if len(raw) > 5_000_000:
        raise ValueError('Saved evaluation exceeds the report limit')
    report = strict_json_loads(raw)
    if not isinstance(report, dict) or not isinstance(report.get('dataset'), dict) or not isinstance(report.get('results'), list):
        raise ValueError('Saved evaluation has an invalid schema')
    expected_dataset = hashlib.sha256((ROOT / 'data' / 'evaluation.json').read_bytes()).hexdigest()
    if report.get('corpus_fingerprint') != engine.index.fingerprint or report['dataset'].get('fingerprint') != expected_dataset or report.get('implementation_fingerprint') != IMPLEMENTATION_FINGERPRINT:
        raise ValueError('Saved evaluation is stale; rerun it for this corpus, dataset and implementation')
    assert_current_sources(engine)
    expected_challenge = hashlib.sha256((ROOT / 'data' / 'challenge.json').read_bytes()).hexdigest()
    if not isinstance(report.get('challenge'), dict) or report['challenge'].get('fingerprint') != expected_challenge:
        raise ValueError('Saved review probes are stale; rerun the evaluation')
    if {r.get('algorithm') for r in report['results'] if isinstance(r, dict)} != {'bm25', 'hybrid'} or len(report['results']) != 2:
        raise ValueError('Saved evaluation is missing a comparison method')
    for result in report['results']:
        metrics = result.get('metrics')
        cases = result.get('cases')
        if not isinstance(metrics, dict) or not isinstance(cases, list) or len(cases) != report['dataset'].get('cases'):
            raise ValueError('Saved evaluation case counts are invalid')
        for key in ['recall_at_3', 'mrr_at_3', 'abstention_accuracy', 'answerable_coverage']:
            if not isinstance(metrics.get(key), (int, float)) or isinstance(metrics[key], bool) or not 0 <= metrics[key] <= 1:
                raise ValueError('Saved evaluation metrics are invalid')
    snapshot = fixture_snapshot(ROOT)
    validate_report(report, snapshot.data)
    snapshot.assert_current()
    return report


def percentile(values: list[float], quantile: float) -> float:
    """Nearest-rank percentile, documented for very small sample sizes."""
    return nearest_rank(values, quantile)


def evaluate(engine: EvidenceEngine | None = None, save: bool = True) -> dict:
    engine = engine or EvidenceEngine()
    assert_current_sources(engine)
    snapshot = fixture_snapshot(ROOT)
    dataset = snapshot.data['evaluation']
    documents = {d['id'] for d in snapshot.data['corpus']['documents']}
    if snapshot.hashes['corpus'] != engine.index.fingerprint:
        raise SourcesChangedError('Evaluation corpus does not match the loaded index')
    results = []
    for algorithm in ['bm25', 'hybrid']:
        rows = []
        for case in dataset['cases']:
            response = engine.query(case['question'], algorithm=algorithm, top_k=3)
            retrieved, abstained, latency_ms = outcome(response, documents)
            if case['should_abstain']:
                passed = abstained
            else:
                rank = next((i for i, doc in enumerate(retrieved, 1) if doc in case['expected_ids']), 0)
                passed = rank > 0 and not abstained
            rows.append({**case, 'retrieved_ids': retrieved, 'status': response['status'], 'passed': passed, 'latency_ms': latency_ms})
        metrics, by_language = summarize(rows)
        results.append({'algorithm': algorithm, 'metrics': metrics, 'by_language': by_language, 'cases': rows})
    report = {'created_at': datetime.now(UTC).isoformat(), 'implementation_fingerprint': IMPLEMENTATION_FINGERPRINT,
              'dataset': {'name': dataset['name'], 'cases': len(dataset['cases']), 'answerable': sum(not c['should_abstain'] for c in dataset['cases']), 'unanswerable': sum(c['should_abstain'] for c in dataset['cases']), 'synthetic': True, 'fingerprint': snapshot.hashes['evaluation'], 'limitations': dataset['limitations']},
              'environment': {'python': platform.python_version(), 'platform': platform.system(), 'machine': platform.machine()},
              'measurement': 'One local pass per method, 3 retrieved documents, no LLM calls. p95 uses nearest-rank. Retrieval/guardrail latency only; excludes HTTP and UI. recall_at_3 includes abstention gating.',
              'corpus_fingerprint': engine.index.fingerprint, 'results': results}
    challenge_path = ROOT / 'data' / 'challenge.json'
    if challenge_path.exists():
        challenge = snapshot.data['challenge']
        challenge_results = []
        for algorithm in ['bm25', 'hybrid']:
            challenge_rows = []
            for case in challenge['cases']:
                response = engine.query(case['question'], algorithm=algorithm)
                retrieved, abstained, _latency = outcome(response, documents)
                challenge_rows.append({**case, 'status': response['status'], 'source_match': response['status'] == 'evidence_found', 'retrieved_ids': retrieved, 'support_assessment': response['support_assessment']})
            unsupported = [c for c in challenge_rows if c['id'].startswith('U')]
            challenge_results.append({'algorithm': algorithm, 'unsupported_cases': len(unsupported), 'unsupported_source_matches': sum(c['source_match'] for c in unsupported), 'cases': challenge_rows})
        report['challenge'] = {'name': challenge['name'], 'note': challenge['note'], 'fingerprint': snapshot.hashes['challenge'], 'results': challenge_results}
    snapshot.assert_current()
    assert_current_sources(engine)
    validate_report(report, snapshot.data)
    if save:
        REPORT.parent.mkdir(exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=REPORT.parent, suffix='.json')
        try:
            with os.fdopen(fd, 'w') as f:
                json.dump(report, f, ensure_ascii=False, indent=2, allow_nan=False)
                f.write('\n')
            snapshot.assert_current()
            assert_current_sources(engine)
            Path(tmp).replace(REPORT)
        finally:
            Path(tmp).unlink(missing_ok=True)
    return report


if __name__ == '__main__':
    result = evaluate()
    print(json.dumps({r['algorithm']: r['metrics'] for r in result['results']}, indent=2))
    print(f'Report: {REPORT}')
