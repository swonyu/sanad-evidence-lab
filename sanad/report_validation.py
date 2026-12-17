"""Validate evidence outcomes and recompute the local workbench's report summaries."""
from __future__ import annotations

import math
import statistics

STATUSES = {'evidence_found', 'abstained', 'blocked'}


def outcome(response: dict, documents: set[str]) -> tuple[list[str], bool, float]:
    if not isinstance(response, dict) or type(response.get('status')) is not str or response['status'] not in STATUSES:
        raise ValueError('Unknown engine status cannot count as a successful abstention')
    citations = response.get('citations')
    if not isinstance(citations, list) or any(not isinstance(c, dict) for c in citations):
        raise ValueError('Engine citations must be records')
    ids = [c.get('id') for c in citations]
    validate_ids(ids, documents)
    found = response['status'] == 'evidence_found'
    if bool(ids) != found:
        raise ValueError('Engine status contradicts its source records')
    if response.get('support_assessment') != 'not_assessed':
        raise ValueError('Offline evaluation cannot claim model-assessed support')
    if not isinstance(response.get('trace'), dict):
        raise ValueError('Engine trace must be a record')
    latency = response['trace'].get('latency_ms')
    validate_latency(latency)
    return ids, not found, latency


def validate_ids(ids, documents: set[str]) -> None:
    if not isinstance(ids, list) or len(ids) > 3 or any(type(i) is not str or i not in documents for i in ids) or len(set(ids)) != len(ids):
        raise ValueError('Report source IDs must be unique known sources, at most three')


def validate_latency(latency) -> None:
    if type(latency) not in {int, float} or not 0 <= latency <= 3_600_000:
        raise ValueError('Latency must be finite and between zero and one hour in milliseconds')


def nearest_rank(values: list[float], quantile: float) -> float:
    if not values:
        return 0.0
    if not 0 < quantile <= 1:
        raise ValueError('Quantile must be in (0, 1]')
    return sorted(values)[max(0, math.ceil(quantile * len(values)) - 1)]


def summarize(rows: list[dict]) -> tuple[dict, dict]:
    supported = [r for r in rows if not r['should_abstain']]
    negatives = [r for r in rows if r['should_abstain']]
    if not supported or not negatives:
        raise ValueError('Evaluation requires both supported and negative cases')
    ranks = [next((i for i, doc in enumerate(r['retrieved_ids'], 1) if doc in r['expected_ids']), 0) for r in supported]
    latencies = [r['latency_ms'] for r in rows]
    metrics = {
        'recall_at_3': round(sum(r > 0 for r in ranks) / len(ranks), 4),
        'mrr_at_3': round(sum(1 / r if r else 0 for r in ranks) / len(ranks), 4),
        'abstention_accuracy': round(sum(r['status'] != 'evidence_found' for r in negatives) / len(negatives), 4),
        'answerable_coverage': round(sum(r['status'] == 'evidence_found' for r in supported) / len(supported), 4),
        'p50_ms': round(statistics.median(latencies), 3),
        'p95_ms': round(nearest_rank(latencies, .95), 3),
        'passed': sum(r['passed'] for r in rows), 'total': len(rows),
    }
    by_language = {}
    for language in ['ar', 'en']:
        subset = [r for r in supported if r['language'] == language]
        if not subset:
            raise ValueError('Each evaluation language must contain supported cases')
        by_language[language] = {'cases': len(subset), 'recall_at_3': round(sum(r['passed'] for r in subset) / len(subset), 4)}
    return metrics, by_language


def _canonical_rows(rows, cases: list[dict], documents: set[str], challenge=False) -> None:
    if not isinstance(rows, list) or len(rows) != len(cases):
        raise ValueError('Report case counts do not match the canonical fixtures')
    for row, canonical in zip(rows, cases, strict=True):
        if not isinstance(row, dict) or any(type(row.get(k)) is not type(v) or row.get(k) != v for k, v in canonical.items()):
            raise ValueError('Report case identity or expectations differ from canonical fixtures')
        if type(row.get('status')) is not str or row['status'] not in STATUSES:
            raise ValueError('Report status must identify an actual outcome')
        ids = row.get('retrieved_ids')
        validate_ids(ids, documents)
        found = row['status'] == 'evidence_found'
        if bool(ids) != found:
            raise ValueError('Report status contradicts retrieved IDs')
        if challenge:
            if type(row.get('source_match')) is not bool or row['source_match'] != found or row.get('support_assessment') != 'not_assessed':
                raise ValueError('Review-probe source match or support label is contradictory')
        else:
            passed = not found if canonical['should_abstain'] else found and bool(set(ids) & set(canonical['expected_ids']))
            if type(row.get('passed')) is not bool or row['passed'] != passed:
                raise ValueError('Report pass label contradicts the canonical expectation')
            validate_latency(row.get('latency_ms'))


def validate_report(report: dict, fixtures: dict) -> None:
    documents = {d['id'] for d in fixtures['corpus']['documents']}
    dataset = fixtures['evaluation']
    expected_metadata = {'name': dataset['name'], 'cases': len(dataset['cases']),
                         'answerable': sum(not c['should_abstain'] for c in dataset['cases']),
                         'unanswerable': sum(c['should_abstain'] for c in dataset['cases']),
                         'synthetic': True, 'limitations': dataset['limitations']}
    if any(type(report['dataset'].get(k)) is not type(v) or report['dataset'].get(k) != v for k, v in expected_metadata.items()):
        raise ValueError('Report dataset metadata differs from the current fixtures')
    if [r.get('algorithm') for r in report['results']] != ['bm25', 'hybrid']:
        raise ValueError('Report must contain both methods in canonical order')
    for result in report['results']:
        _canonical_rows(result.get('cases'), dataset['cases'], documents)
        metrics, languages = summarize(result['cases'])
        recorded = result.get('metrics')
        if not isinstance(recorded, dict) or any(type(recorded.get(k)) not in ({int} if k in {'passed', 'total'} else {int, float}) for k in metrics):
            raise ValueError('Report metrics must contain numeric values, never boolean counts or rates')
        recorded_languages = result.get('by_language')
        if not isinstance(recorded_languages, dict) or set(recorded_languages) != {'ar', 'en'}:
            raise ValueError('Language summaries must contain both named language slices')
        for value in recorded_languages.values():
            if not isinstance(value, dict) or type(value.get('cases')) is not int or type(value.get('recall_at_3')) not in {int, float} or not 0 <= value['recall_at_3'] <= 1:
                raise ValueError('Language summary counts/rates have invalid types or ranges')
        if recorded != metrics or recorded_languages != languages:
            raise ValueError('Report summaries contradict their case-level outcomes')
    expected_challenge = fixtures['challenge']
    challenge = report['challenge']
    if not isinstance(challenge.get('results'), list) or any(not isinstance(row, dict) for row in challenge['results']):
        raise ValueError('Review-probe method results must be records')
    if challenge.get('name') != expected_challenge['name'] or challenge.get('note') != expected_challenge['note'] or [r.get('algorithm') for r in challenge.get('results', [])] != ['bm25', 'hybrid']:
        raise ValueError('Review-probe metadata or comparison methods are inconsistent')
    for result in challenge['results']:
        _canonical_rows(result.get('cases'), expected_challenge['cases'], documents, challenge=True)
        unsupported = [c for c in result['cases'] if c['id'].startswith('U')]
        for key, expected in [('unsupported_cases', len(unsupported)), ('unsupported_source_matches', sum(c['source_match'] for c in unsupported))]:
            if type(result.get(key)) is not int or result[key] != expected:
                raise ValueError('Review-probe counters contradict their recorded outcomes')
