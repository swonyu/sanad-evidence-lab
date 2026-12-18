"""Opt-in frozen evidence review. No inference occurs on import or during prepare.

Uses the application's unchanged selector and engine. Never downloads a model,
changes a prompt, tunes retrieval, or grades the model's own support assertion.
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import itertools
import json
import math
import os
import platform
import re
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from . import engine
from .retrieval import ROOT, EvidenceIndex, source_fingerprint
from .validation import strict_json_loads

JUDGMENTS = ROOT / 'data' / 'selector_judgments.json'
COHORTS = {'authored_supported': 36, 'unsupported_detail': 20,
           'original_guard_control': 12, 'development_control': 12}
CONDITIONS = ('whole_pipeline', 'fixed_candidates')
ERRORS = {'timeout', 'transport_error', 'invalid_output', 'model_identity_changed', 'unexpected_error'}
ALLOWED_SKIPS = {'guard_skip', 'no_candidates'}
CONTEXT = {'method': 'conservative_utf8_byte_admission', 'template_reserve': 1024,
           'output_reserve': 100, 'effective_token_count': 'unknown',
           'context_fit_verified': False,
           'limitation': 'UTF-8 bytes plus a 1024-token assumed template allowance is a conservative admission heuristic, not a verified tokenizer or provider-truncation bound.'}


def digest(value: object) -> str:
    raw = value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=False, sort_keys=True,
                                                          separators=(',', ':'), allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()


def read_json(path: Path) -> dict:
    value = strict_json_loads(path.read_bytes())
    if not isinstance(value, dict):
        raise ValueError('Expected a JSON object')
    return value


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def identities() -> dict:
    paths = sorted((ROOT / 'sanad').glob('*.py')) + [ROOT / 'pyproject.toml']
    paths += [ROOT / 'data' / name for name in
              ('corpus.json', 'evaluation.json', 'challenge.json', 'selector_judgments.json')]
    return {str(p.relative_to(ROOT)): digest(p.read_bytes()) for p in paths}


def minimal_sets(facts: list[dict]) -> list[list[str]]:
    """All inclusion-minimal covering source sets, not merely any-source relevance."""
    alternatives = [{s['source_id'] for s in f['supports']} for f in facts]
    if not alternatives or any(not a for a in alternatives):
        return []
    candidates = {frozenset(p) for p in itertools.product(*alternatives)}
    return sorted(sorted(s) for s in candidates if not any(t < s for t in candidates))


def validate_judgments(data: dict, index: EvidenceIndex | None = None) -> None:
    index = index or EvidenceIndex()
    docs = {d['id']: d for d in index.documents}
    require(data.get('schema_version') == 1 and data.get('rubric_version') == 'source-facts-v1',
            'Unknown judgment schema or rubric')
    require(data.get('synthetic') is True and data.get('corpus_sha256') == index.fingerprint,
            'Judgments do not identify this synthetic corpus')
    require(data.get('source_identities') == {k: d['source_sha256'] for k, d in docs.items()},
            'Source identity mismatch')
    require(data.get('annotation_date') == '2026-11-10', 'Unexpected annotation date')
    annotation = data.get('annotation', {})
    require(all(isinstance(annotation.get(k), str) and annotation[k] for k in
                ('author_role', 'reviewer_role', 'independence_limitations')), 'Missing annotation provenance')
    require(isinstance(annotation.get('disagreements'), list), 'Missing disagreement record')
    originals = {}
    for name in ('evaluation.json', 'challenge.json'):
        raw = (ROOT / 'data' / name).read_bytes()
        require(data.get('input_sha256', {}).get(name) == digest(raw), 'Original fixture changed')
        originals[name] = strict_json_loads(raw)['cases']
    cases = data.get('cases')
    require(isinstance(cases, list) and len(cases) == sum(COHORTS.values()), 'Incomplete judgment cases')
    ids = [c['id'] for c in cases]
    require(len(ids) == len(set(ids)), 'Duplicate case ID')
    expected_originals = {c['id']: c for c in originals['evaluation.json']}
    expected_originals.update({c['id']: c for c in originals['challenge.json'][:20]})
    require(data.get('unscored_qualitative_probes') == originals['challenge.json'][20:],
            'Qualitative probe questions or labels changed')
    for cohort, count in COHORTS.items():
        cohort_ids = [c['id'] for c in cases if c['cohort'] == cohort]
        require(len(cohort_ids) == count and data.get('cohort_ids', {}).get(cohort) == cohort_ids,
                'Cohort manifest is incomplete or inconsistent')
    require(set(data['cohort_ids']) == set(COHORTS), 'Unexpected cohort')
    require(set(expected_originals) == {c['id'] for c in cases if c['original_record'] is not None},
            'Missing original case')
    for case in cases:
        cid, lang = case['id'], case['language']
        require(lang in {'en', 'ar'} and isinstance(case['question'], str) and bool(case['question']),
                'Invalid question or language')
        if cid in expected_originals:
            original = expected_originals[cid]
            require(case['original_record'] == original and case['question'] == original['question'],
                    'Original question or label changed')
            cohort = ('authored_supported' if cid.startswith('answer-') else
                      'original_guard_control' if cid.startswith('abstain-') else 'unsupported_detail')
            require(case['cohort'] == cohort, 'Original case assigned to wrong cohort')
        else:
            require(case['cohort'] == 'development_control' and case['control_kind'] in
                    {'contact', 'explicit_absence', 'supported_negative', 'multi_source', 'partial'},
                    'Unknown development control')
        require(case.get('annotation_status') in {'authored_development', 'unresolved'},
                'Unknown annotation status')
        require(isinstance(case.get('rationale'), str) and bool(case['rationale']), 'Missing rationale')
        facts = case.get('facts')
        require(isinstance(facts, list) and bool(facts), 'Requested facts are required')
        fact_ids = [f['id'] for f in facts]
        require(fact_ids == case['requested_fact_ids'] and len(fact_ids) == len(set(fact_ids)),
                'Fact identifiers are inconsistent')
        review_facts = facts + case.get('interpretations', {}).get('supported_alternative_facts', [])
        if case['annotation_status'] == 'unresolved':
            require(any(d.get('case_id') == cid and d.get('status') == 'unresolved'
                        for d in annotation['disagreements']), 'Unresolved interpretation has no disagreement record')
        for fact in review_facts:
            require(isinstance(fact.get('meaning'), str) and bool(fact['meaning']) and
                    isinstance(fact.get('rationale'), str) and bool(fact['rationale']), 'Missing fact meaning')
            require(fact.get('polarity') in {'affirm', 'deny', 'unavailable', 'conflicting'}, 'Unknown polarity')
            require(fact.get('searched_source_ids') == sorted(docs), 'Incomplete missing-fact search scope')
            supports = fact.get('supports')
            require(isinstance(supports, list), 'Invalid supporting spans')
            require((not supports) == (fact['polarity'] == 'unavailable'), 'Unavailable facts cannot have spans')
            for span in supports:
                doc = docs.get(span['source_id'])
                require(doc is not None and span['source_sha256'] == doc['source_sha256'],
                        'Supporting source identity mismatch')
                text = doc['text_' + lang]
                require(span['language'] == lang and type(span['start']) is int and type(span['end']) is int,
                        'Supporting span language or offset mismatch')
                require(0 <= span['start'] < span['end'] <= len(text) and
                        text[span['start']:span['end']] == span['text'], 'Supporting span is not exact')
        known = sum(bool(f['supports']) for f in facts)
        expected = ('conflicting' if any(f['polarity'] == 'conflicting' for f in facts) else
                    'sufficient' if known == len(facts) else 'partial' if known else 'insufficient')
        require(case['disposition'] == expected, 'Disposition contradicts requested facts')
        sets = minimal_sets(facts) if expected == 'sufficient' else []
        require(case['minimal_source_sets'] == sets, 'Incorrect minimal evidence sets')
        require(case['single_paragraph_sufficient_ids'] == sorted(s[0] for s in sets if len(s) == 1),
                'Incorrect single-paragraph sufficiency')


def grade(case: dict, candidates: list[dict], selected_id: str | None,
          displayed: str | None, decision: str) -> dict:
    """Grade frozen source spans, never a model's supported boolean."""
    candidate_ids = {d['id'] for d in candidates}
    supported_candidate_ids = {d['id'] for d in candidates if d['source_sha256'] == source_fingerprint(d)
                               and any(s['source_id'] == d['id'] and s['source_sha256'] == d['source_sha256']
                                       for f in case['facts'] for s in f['supports'])}
    selected = next((d for d in candidates if d['id'] == selected_id), None)
    integrity = bool(selected and displayed == selected['text_' + case['language']] and
                     selected['source_sha256'] == source_fingerprint(selected))
    covered = [f['id'] for f in case['facts'] if integrity and any(
        s['source_id'] == selected_id and s['source_sha256'] == selected['source_sha256'] and
        displayed[s['start']:s['end']] == s['text'] for s in f['supports'])]
    adequate = (case['annotation_status'] != 'unresolved' and case['disposition'] == 'sufficient'
                and selected_id in case['single_paragraph_sufficient_ids']
                and len(covered) == len(case['facts']))
    error = decision in ERRORS or decision in {'context_skip', 'budget_skip', 'model_unavailable', 'interrupted', 'not_selected'}
    abstained = selected_id is None and decision in {'explicit_abstention', 'guard_skip', 'no_candidates'}
    expected_ids = (case.get('original_record') or {}).get('expected_ids', [])
    return {'label_disposition': case['disposition'], 'label_resolved': case['annotation_status'] != 'unresolved',
            'legacy_source_hit': bool(candidate_ids & set(expected_ids)) if expected_ids else None,
            'source_set_complete': any(set(s) <= supported_candidate_ids for s in case['minimal_source_sets']),
            'displayed_paragraph_integrity': integrity, 'displayed_paragraph_adequate': bool(adequate),
            'supported_negative_answer': bool(adequate and any(f['polarity'] == 'deny' for f in case['facts'])),
            'covered_fact_ids': covered,
            'missing_fact_ids': [f['id'] for f in case['facts'] if f['id'] not in covered],
            'unavailable_fact_ids': [f['id'] for f in case['facts'] if f['polarity'] == 'unavailable'],
            'partial_coverage': bool(covered) and not adequate,
            'erroneous_selection': selected_id is not None and not adequate,
            'false_abstention': abstained and bool(case['single_paragraph_sufficient_ids']),
            'multi_source_abstention': abstained and case['disposition'] == 'sufficient' and
                not case['single_paragraph_sufficient_ids'],
            'correct_abstention': abstained and case['disposition'] == 'insufficient',
            'error_is_not_abstention': bool(error), 'decision': decision}


def baseline_selection(result: dict, candidates: list[dict], lang: str) -> tuple[str | None, str | None]:
    if result['status'] != 'evidence_found':
        return None, None
    sid = result['generation'].get('selected_document_id') or candidates[0]['id']
    return sid, result['answer']


def freeze_result(result: dict) -> dict:
    """Preserve visible behavior, omit only non-reproducible clocks/request IDs."""
    return {k: v for k, v in result.items() if k != 'trace'} | {
        'guardrails': result['trace']['guardrails'], 'query_language': result['trace']['query_language']}


def capture_request(question: str, candidates: list[dict], model: str) -> dict | None:
    if not candidates:
        return None
    captured = []

    def fake_transport(path, payload=None, timeout=None):
        require(path == '/api/generate', 'Unexpected selector endpoint')
        captured.append(payload)
        return {'response': '{"supported":false}'}

    with patch.object(engine, 'local_json', fake_transport):
        engine.select_quote(question, candidates, model)
    require(len(captured) == 1, 'Selector request is not a single call')
    return captured[0]


def context_assessment(request: dict | None) -> dict:
    if request is None:
        return {**CONTEXT, 'admitted': False, 'reason': 'no_prompt'}
    size = len(request['prompt'].encode('utf-8'))
    bound = size + CONTEXT['template_reserve'] + CONTEXT['output_reserve']
    return {**CONTEXT, 'prompt_utf8_bytes': size, 'admission_bound': bound,
            'num_ctx': request['options']['num_ctx'], 'admitted': bound <= request['options']['num_ctx']}


def validate_budget(budget: dict) -> None:
    require(set(budget) == {'max_calls', 'max_requests', 'max_seconds', 'call_timeout'}, 'Invalid budget fields')
    for key in ('max_calls', 'max_requests'):
        require(type(budget[key]) is int and 1 <= budget[key] <= 1000, 'Call caps must be between 1 and 1000')
    for key in ('max_seconds', 'call_timeout'):
        require(type(budget[key]) in {int, float} and math.isfinite(budget[key]) and
                0 < budget[key] <= 7200, 'Time caps must be finite, positive and at most two hours')
    require(budget['call_timeout'] <= budget['max_seconds'], 'Per-call timeout exceeds total time cap')


def guard_causality(index: EvidenceIndex) -> dict:
    """Prespecified offline ablation on all 48 original cases, not model credit."""
    cases = read_json(ROOT / 'data' / 'evaluation.json')['cases']
    app = engine.EvidenceEngine(index)
    records = []
    for algorithm in ('bm25', 'hybrid'):
        for case in cases:
            before = app.query(case['question'], algorithm, generate=False)
            with patch.object(engine, 'NOT_COVERED', []):
                after = app.query(case['question'], algorithm, generate=False)
            records.append({'case_id': case['id'], 'algorithm': algorithm,
                            'with_gap_guard': before['status'], 'without_gap_guard': after['status'],
                            'changed': before['status'] != after['status']})
    return {'scope': '48 original questions under each retrieval algorithm; only NOT_COVERED removed in memory',
            'records': records, 'model_calls': 0,
            'changed_ids_by_algorithm': {a: [r['case_id'] for r in records if r['algorithm'] == a and r['changed']]
                                         for a in ('bm25', 'hybrid')}}


def prepare(model: str, budget: dict, algorithm: str = 'hybrid',
            conditions: tuple | list = CONDITIONS, cohorts: tuple | list = tuple(COHORTS)) -> dict:
    require(isinstance(model, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}', model)
            is not None and 'cloud' not in model.lower(), 'Explicit local model name required')
    require(algorithm in {'hybrid', 'bm25'}, 'Unknown algorithm')
    validate_budget(budget)
    require(bool(conditions) and len(conditions) == len(set(conditions)) and
            set(conditions) <= set(CONDITIONS), 'Select known, nonduplicate conditions')
    require(bool(cohorts) and len(cohorts) == len(set(cohorts)) and
            set(cohorts) <= set(COHORTS), 'Select known, nonduplicate cohorts')
    index = EvidenceIndex()
    judgments = read_json(JUDGMENTS)
    validate_judgments(judgments, index)
    app = engine.EvidenceEngine(index)
    documents = {d['id']: d for d in index.documents}
    rows = []
    for case in judgments['cases']:
        raw = index.retrieve(case['question'], algorithm, 3, title_aware=False)
        visible = app.query(case['question'], algorithm, 3, generate=False)
        ranking_query = visible['trace']['ranking_query']
        ranked = index.retrieve(ranking_query, algorithm, 3)
        selected_docs = []
        for citation in visible['citations']:
            rank = citation['rank']
            require(type(rank) is int and 1 <= rank <= len(ranked), 'Invalid retrieval rank')
            doc = ranked[rank - 1]
            require(all(type(doc[key]) is type(value) and doc[key] == value for key, value in citation.items()),
                    'Citation differs from retrieval')
            selected_docs.append(doc)
        for condition in CONDITIONS:
            candidates = raw if condition == 'fixed_candidates' else selected_docs
            if condition == 'whole_pipeline':
                baseline = freeze_result(visible)
                skip = None if candidates else ('guard_skip' if visible['reason'] in
                                                {'instruction_override_detected', 'detail_not_covered_by_sources', 'unmatched_detail'}
                                                else 'no_candidates')
            else:
                skip = None if candidates else 'no_candidates'
                baseline = {'status': 'evidence_found' if candidates else 'abstained',
                            'answer': candidates[0]['text_' + case['language']] if candidates else '',
                            'generation': {'attempted': False, 'used': False},
                            'note': 'First raw retrieved paragraph, bypassing pipeline guards; not product behavior.'}
            request = capture_request(case['question'], candidates, model)
            selected, paragraph = baseline_selection(baseline, candidates, case['language'])
            row = {'case_id': case['id'], 'condition': condition, 'cohort': case['cohort'],
                   'question': case['question'], 'candidates': candidates,
                   'scheduled': condition in conditions and case['cohort'] in cohorts,
                   'candidate_sha256': digest(candidates), 'baseline': baseline,
                   'baseline_grade': grade(case, candidates, selected, paragraph, skip or 'selected'),
                   'pre_model_skip': skip, 'request': request,
                   'request_sha256': digest(request),
                   'prompt_sha256': digest(request['prompt'].encode()) if request else None,
                   'settings_sha256': digest({k: v for k, v in request.items() if k != 'prompt'}) if request else None,
                   'context': context_assessment(request)}
            # Ensure identities refer to canonical corpus records, not any rewritten source.
            require(all(d['source_sha256'] == documents[d['id']]['source_sha256'] for d in candidates),
                    'Candidate source mismatch')
            rows.append(row)
    return {'schema_version': 1, 'protocol': 'frozen-selector-v1', 'model': model,
            'algorithm': algorithm, 'top_k': 3,
            'runtime': {'python_version': sys.version, 'platform': platform.platform()}, 'budget': budget, 'input_code_sha256': identities(),
            'judgments_sha256': digest(judgments), 'conditions': list(CONDITIONS),
            'selected_conditions': list(conditions), 'selected_cohorts': list(cohorts), 'rows': rows,
            'cohort_ids': judgments['cohort_ids'], 'unscored_qualitative_probes': judgments['unscored_qualitative_probes'],
            'limitations': judgments['annotation'], 'context_policy': CONTEXT,
            'execution_order': 'Fixture order; whole pipeline then fixed candidates per case. No retries or stability repeats.',
            'guard_causality': guard_causality(index),
            'cold_load_protocol': 'First attempted generation is separately flagged; provider load_duration retained when present. No warmup calls.'}


class BudgetStop(Exception):
    pass


class IdentityChanged(Exception):
    pass


class Meter:
    def __init__(self, budget: dict, transport=None, clock=None):
        self.budget = budget
        self.transport = transport or engine.local_json
        self.clock = clock or time.monotonic
        self.started = self.clock()
        self.requests = 0
        self.calls = 0
        self.audit = []

    def request(self, path, payload=None, timeout=None):
        remaining = self.budget['max_seconds'] - (self.clock() - self.started)
        if remaining <= 0 or self.requests >= self.budget['max_requests']:
            raise BudgetStop('Total time or HTTP request cap reached')
        if path == '/api/generate' and self.calls >= self.budget['max_calls']:
            raise BudgetStop('Total model-call cap reached')
        self.requests += 1
        if path == '/api/generate':
            self.calls += 1
        timeout = min(remaining, self.budget['call_timeout'], timeout or self.budget['call_timeout'])
        started = self.clock()
        entry = {'path': path, 'request_sha256': digest(payload), 'timeout_seconds': timeout,
                 'model_call_number': self.calls if path == '/api/generate' else None}
        self.audit.append(entry)
        try:
            response = self.transport(path, payload, timeout=timeout)
            # Only model output is retained verbatim. Provider configuration is not.
            if path == '/api/generate':
                entry['response'] = response
            return response
        except BaseException as exc:
            entry['error_type'] = type(exc).__name__
            entry['error'] = str(exc)[:500]
            raise
        finally:
            entry['elapsed_seconds'] = self.clock() - started


def model_identity(meter: Meter, model: str, show: bool = True) -> dict:
    tags = meter.request('/api/tags')
    require(isinstance(tags, dict) and isinstance(tags.get('models'), list), 'Malformed model inventory')
    matches = [m for m in tags['models'] if isinstance(m, dict) and m.get('name') == model]
    require(len(matches) == 1, 'Explicitly selected model is absent or ambiguous; no substitution')
    item = matches[0]

    def local(record):
        return (not record.get('remote_model') and not record.get('remote_host') and
                isinstance(record.get('details'), dict) and record['details'].get('format') in
                {'gguf', 'safetensors'})

    require(local(item) and type(item.get('size')) in {int, float} and
            1_000_000 < item['size'] <= 10_000_000_000_000 and 'cloud' not in model.lower(),
            'Selected model is not verified local weights')
    if show:
        shown = meter.request('/api/show', {'model': model})
        require(isinstance(shown, dict) and local(shown), 'Local weight metadata unavailable')
        # Hash configuration without storing the template, system text or unrelated fields.
        config = {k: shown[k] for k in ('template', 'parameters', 'model_info', 'system') if k in shown}
        config_hash = digest(config) if config else 'unknown'
    else:
        config_hash = 'unknown'
    raw_digest = item.get('digest')
    immutable = raw_digest if isinstance(raw_digest, str) and re.fullmatch(r'(sha256:)?[0-9a-f]{64}', raw_digest) else 'unknown'
    return {'name': model, 'digest': immutable, 'size': item['size'],
            'format': item['details']['format'], 'configuration_sha256': config_hash,
            'provider_version': 'unknown', 'local_weights_verified': True,
            'identity_limitations': 'A local inventory is not a weight-file attestation. Unknown digest remains unknown; tag-to-inference race cannot be eliminated by this API.'}


def error_category(exc: Exception) -> str:
    if isinstance(exc, BudgetStop):
        return 'budget_skip'
    if isinstance(exc, IdentityChanged):
        return 'model_identity_changed'
    if isinstance(exc, TimeoutError):
        return 'timeout'
    if isinstance(exc, (OSError, http.client.HTTPException)):
        return 'transport_error'
    if isinstance(exc, (ValueError, KeyError, TypeError, RecursionError)):
        return 'invalid_output'
    return 'unexpected_error'


def run_row(row: dict, case: dict, plan: dict, index: EvidenceIndex, meter: Meter,
            identity: dict | None, unavailable: str | None = None) -> dict:
    start = meter.clock()
    audit_start, calls_before = len(meter.audit), meter.calls
    selected, paragraph = None, None
    outcome = row['pre_model_skip'] if row['scheduled'] else 'not_selected'
    error = None
    accepted = False
    pipeline_result = None
    fallback = False
    if not outcome and unavailable:
        outcome = ('interrupted' if unavailable.startswith('Interrupted') else
                   'budget_skip' if unavailable.startswith('BudgetStop:') else 'model_unavailable')
        error = unavailable
    if not outcome and not row['context']['admitted']:
        outcome = 'context_skip'
    original_selector = engine.select_quote

    def selector(question, candidates, model):
        nonlocal selected, paragraph, outcome, error, accepted
        try:
            require(question == row['question'] and model == plan['model'] and
                    digest(candidates) == row['candidate_sha256'], 'Frozen selector input changed')
            current = model_identity(meter, model, show=False)
            if any(current[k] != identity[k] for k in ('name', 'digest', 'size', 'format')):
                raise IdentityChanged('Local model inventory identity changed after the run was frozen')

            def captured_transport(path, payload=None, timeout=None):
                require(path == '/api/generate' and digest(payload) == row['request_sha256'],
                        'Frozen prompt or settings changed')
                return meter.request(path, payload, timeout)

            with patch.object(engine, 'local_json', captured_transport):
                result = original_selector(question, candidates, model)
            if result is None:
                outcome = 'explicit_abstention'
            else:
                paragraph, selected = result
                outcome = 'selected'
            accepted = True
            return result
        except Exception as exc:
            outcome, error = error_category(exc), f'{type(exc).__name__}: {str(exc)[:500]}'
            # Application catches ValueError and displays its actual extractive fallback.
            raise ValueError('Review selector failed: ' + outcome) from exc

    if outcome is None:
        if row['condition'] == 'whole_pipeline':
            with patch.object(engine, 'model_status', return_value={'available': True, 'model': plan['model']}), \
                    patch.object(engine, 'select_quote', selector):
                pipeline_result = freeze_result(engine.EvidenceEngine(index).query(
                    row['question'], plan['algorithm'], 3, generate=True))
            fallback = bool(pipeline_result['generation']['error'])
        else:
            try:
                selector(row['question'], row['candidates'], plan['model'])
            except ValueError:
                pass
    elif row['condition'] == 'whole_pipeline' and outcome != 'not_selected':
        if outcome in ALLOWED_SKIPS:
            # Guards do not consult model status. This still executes the unchanged app path.
            pipeline_result = freeze_result(engine.EvidenceEngine(index).query(
                row['question'], plan['algorithm'], 3, generate=True))
        else:
            with patch.object(engine, 'model_status', return_value={
                    'available': False, 'model': None,
                    'reason': f'Review inference unavailable ({outcome}).'}):
                pipeline_result = freeze_result(engine.EvidenceEngine(index).query(
                    row['question'], plan['algorithm'], 3, generate=True))
            fallback = bool(pipeline_result['generation']['error'])
    actual_selected, actual_paragraph = selected, paragraph
    if pipeline_result is not None:
        actual_selected, actual_paragraph = baseline_selection(pipeline_result, row['candidates'], case['language'])
    actual_decision = 'selected' if actual_selected else outcome
    return {'case_id': row['case_id'], 'cohort': row['cohort'], 'condition': row['condition'],
            'candidate_sha256': row['candidate_sha256'], 'request_sha256': row['request_sha256'],
            'scheduled': row['scheduled'], 'outcome': outcome, 'attempted': meter.calls > calls_before, 'accepted': accepted,
            'error': error, 'fallback_shown': fallback, 'selected_id': selected,
            'displayed_paragraph_sha256': digest(paragraph.encode()) if paragraph else None,
            'actual_selected_id': actual_selected,
            'actual_displayed_paragraph_sha256': digest(actual_paragraph.encode()) if actual_paragraph else None,
            'baseline_grade': row['baseline_grade'],
            'selector_grade': grade(case, row['candidates'], selected, paragraph, outcome),
            'actual_grade': grade(case, row['candidates'], actual_selected, actual_paragraph, actual_decision),
            'pipeline_result': pipeline_result,
            'first_generation_attempt': calls_before == 0 and meter.calls > 0,
            'elapsed_seconds': meter.clock() - start, 'transport': meter.audit[audit_start:]}


def summarize(results: list[dict], judgments: dict, plan: dict | None = None) -> dict:
    """Separate the full label manifest, scheduled outcomes, and observed pairs.

    A scheduled transport/context failure remains in the outcome accounting even
    when no component decision exists to compare. Actual pipeline fallback is an
    observed pair, but its inference failure still prevents an improvement claim.
    """
    cases = {c['id']: c for c in judgments['cases']}
    keys = [(r['condition'], r['case_id']) for r in results]
    require(len(keys) == len(set(keys)), 'Duplicate condition/case outcome')
    require(all(r['case_id'] in cases and r['condition'] in CONDITIONS and
                r['cohort'] == cases[r['case_id']]['cohort'] for r in results),
            'Outcome does not match the frozen case manifest')

    def label_counts(ids):
        selected = [cases[cid] for cid in ids]
        resolved = [c for c in selected if c['annotation_status'] != 'unresolved']
        return {'total': len(selected), 'resolved': len(resolved),
                'unresolved': len(selected) - len(resolved),
                'sufficient': sum(c['disposition'] == 'sufficient' for c in resolved),
                'insufficient': sum(c['disposition'] == 'insufficient' for c in resolved),
                'partial': sum(c['disposition'] == 'partial' for c in resolved),
                'conflicting': sum(c['disposition'] == 'conflicting' for c in resolved),
                'single_paragraph_answerable': sum(bool(c['single_paragraph_sufficient_ids']) for c in resolved)}

    def observed(row):
        if not row['scheduled'] or row.get('actual_display_unknown'):
            return False
        if row['condition'] == 'whole_pipeline':
            return row['pipeline_result'] is not None
        # An empty fixed candidate set is an observed deterministic skip, not a
        # model abstention. Other unaccepted component failures have no decision.
        return row['accepted'] or row['outcome'] == 'no_candidates'

    summary = {}
    for condition in CONDITIONS:
        summary[condition] = {}
        for cohort in (*COHORTS, 'primary_56'):
            manifest_ids = {cid for cid, c in cases.items() if c['cohort'] == cohort or
                            cohort == 'primary_56' and c['cohort'] in
                            {'authored_supported', 'unsupported_detail'}}
            rows = [r for r in results if r['condition'] == condition and r['case_id'] in manifest_ids]
            if plan is not None:
                scheduled_ids = {r['case_id'] for r in plan['rows'] if r['condition'] == condition and
                                 r['case_id'] in manifest_ids and r['scheduled']}
                require(all(r['scheduled'] == (r['case_id'] in scheduled_ids) for r in rows),
                        'Outcome schedule differs from the frozen plan')
            else:
                # Without a plan, missing outcomes remain conservatively due.
                # They must not disappear into a favorable complete-subset claim.
                scheduled_ids = manifest_ids - {r['case_id'] for r in rows if not r['scheduled']}
            scheduled = [r for r in rows if r['scheduled']]
            scheduled_recorded_ids = {r['case_id'] for r in scheduled}
            paired = [r for r in scheduled if observed(r)]
            paired_ids = {r['case_id'] for r in paired}
            paired_resolved = [r for r in paired if cases[r['case_id']]['annotation_status'] != 'unresolved']
            sufficient = [r for r in paired_resolved if cases[r['case_id']]['disposition'] == 'sufficient']
            insufficient = [r for r in paired_resolved if cases[r['case_id']]['disposition'] == 'insufficient']
            accepted_resolved = [r for r in scheduled if r['accepted'] and
                                 cases[r['case_id']]['annotation_status'] != 'unresolved']
            gains = [r['case_id'] for r in sufficient if r['actual_grade']['displayed_paragraph_adequate']
                     and not r['baseline_grade']['displayed_paragraph_adequate']]
            losses = [r['case_id'] for r in sufficient if r['baseline_grade']['displayed_paragraph_adequate']
                      and not r['actual_grade']['displayed_paragraph_adequate']]
            errors_before = sum(r['baseline_grade']['erroneous_selection'] for r in insufficient)
            errors_after = sum(r['actual_grade']['erroneous_selection'] for r in insufficient)
            problems = sum(r['outcome'] in ERRORS or r['outcome'] in
                           {'budget_skip', 'context_skip', 'model_unavailable', 'interrupted'} for r in scheduled)
            all_scheduled_observed = bool(scheduled_ids) and scheduled_recorded_ids == scheduled_ids == paired_ids
            full_cohort_scheduled = scheduled_ids == manifest_ids
            record_set_complete = {r['case_id'] for r in rows} == manifest_ids
            eligible = bool(record_set_complete and full_cohort_scheduled and all_scheduled_observed and not problems)
            summary[condition][cohort] = {
                'planned': len(manifest_ids), 'recorded_outcomes': len(rows),
                'manifest_record_set_complete': record_set_complete,
                'scheduled_records': len(scheduled_ids), 'scheduled_recorded_outcomes': len(scheduled),
                'not_selected_records': len(rows) - len(scheduled),
                'scheduled_missing_outcome_ids': sorted(scheduled_ids - scheduled_recorded_ids),
                'actual_observed_records': len(paired),
                'scheduled_unobserved_ids': sorted(scheduled_ids - paired_ids),
                'all_scheduled_observed': all_scheduled_observed,
                'full_cohort_scheduled': full_cohort_scheduled,
                'manifest_label_denominators': label_counts(manifest_ids),
                'scheduled_label_denominators': label_counts(scheduled_ids),
                'observed_paired_label_denominators': label_counts(paired_ids),
                'attempted': sum(r['attempted'] for r in scheduled),
                'accepted': sum(r['accepted'] for r in scheduled),
                'outcomes': dict(sorted(Counter(r['outcome'] for r in rows).items())),
                'scheduled_outcomes': dict(sorted(Counter(r['outcome'] for r in scheduled).items())),
                'fallbacks_shown': sum(r['fallback_shown'] for r in scheduled),
                'paired_baseline_adequate': sum(r['baseline_grade']['displayed_paragraph_adequate'] for r in sufficient),
                'paired_actual_adequate': sum(r['actual_grade']['displayed_paragraph_adequate'] for r in sufficient),
                'paired_baseline_unsupported_selections': errors_before,
                'paired_actual_unsupported_selections': errors_after,
                'actual_false_abstentions': sum(r['actual_grade']['false_abstention'] for r in sufficient),
                'actual_multi_source_abstentions': sum(r['actual_grade']['multi_source_abstention'] for r in sufficient),
                'selector_false_abstentions': sum(r['selector_grade']['false_abstention'] for r in accepted_resolved),
                'selector_correct_abstentions': sum(r['selector_grade']['correct_abstention'] for r in accepted_resolved),
                'selector_erroneous_selections': sum(r['selector_grade']['erroneous_selection'] for r in accepted_resolved),
                'paired_source_set_complete': sum(r['baseline_grade']['source_set_complete'] for r in sufficient),
                'supported_case_gains': gains, 'supported_case_losses': losses,
                'improvement_comparison_eligible': eligible,
                'simple_improvement_criterion_met': bool(eligible and errors_after < errors_before and not losses),
                'inference_problem_count': problems,
                'latency_seconds': {'scheduled_total': sum(r['elapsed_seconds'] for r in scheduled),
                                    'scheduled_maximum': max((r['elapsed_seconds'] for r in scheduled), default=None)},
            }
    return summary


def execute(plan: dict, output: Path, transport=None, clock=None) -> dict:
    """Explicit invocation only. Journal survives partial runs; output is never overwritten."""
    # Rebuild without any model calls. Any corpus/code/judgment/prompt/candidate drift fails closed.
    rebuilt = prepare(plan['model'], plan['budget'], plan['algorithm'],
                      plan['selected_conditions'], plan['selected_cohorts'])
    require(plan == rebuilt, 'Prepared plan differs from current inputs/code/protocol; prepare a new run')
    output.mkdir(parents=False, exist_ok=False)
    journal = (output / 'events.jsonl').open('x', encoding='utf-8')

    def event(value):
        journal.write(json.dumps(value, ensure_ascii=False, allow_nan=False) + '\n')
        journal.flush()
        os.fsync(journal.fileno())

    (output / 'plan.json').write_text(json.dumps(plan, ensure_ascii=False, indent=2) + '\n')
    meter = Meter(plan['budget'], transport, clock)
    judgments = read_json(JUDGMENTS)
    cases = {c['id']: c for c in judgments['cases']}
    index = EvidenceIndex()
    results = []
    identity, unavailable = None, None
    header = {'event': 'frozen_run', 'created_at': datetime.now(UTC).isoformat(),
              'plan_sha256': digest(plan), 'model_identity': 'unknown', 'unsigned': True}
    event(header)
    try:
        try:
            identity = model_identity(meter, plan['model'])
        except Exception as exc:
            unavailable = f'{type(exc).__name__}: {str(exc)[:500]}'
        except KeyboardInterrupt:
            unavailable = 'Interrupted during model verification'
        event({'event': 'pre_inference_identity', 'identity': identity or 'unknown',
               'error': unavailable, 'transport': list(meter.audit)})
        interrupted = False
        for ordinal, row in enumerate(plan['rows']):
            event({'event': 'started', 'ordinal': ordinal, 'case_id': row['case_id'], 'condition': row['condition']})
            call_start, audit_start = meter.calls, len(meter.audit)
            try:
                result = run_row(row, cases[row['case_id']], plan, index, meter, identity,
                                 'Interrupted; remaining calls skipped' if interrupted else unavailable)
            except KeyboardInterrupt:
                interrupted = True
                result = run_row(row, cases[row['case_id']], plan, index, meter, identity,
                                 'Interrupted; remaining calls skipped')
                result['outcome'] = 'interrupted'
                # Preserve the original interrupted call and any provider observations too.
                result['transport'] = meter.audit[audit_start:]
                result['attempted'] = meter.calls > call_start
                result['first_generation_attempt'] = call_start == 0 and meter.calls > 0
                # KeyboardInterrupt escapes the app's exception handler: never invent a displayed fallback.
                result['pipeline_result'] = None
                result['fallback_shown'] = False
                result['actual_selected_id'] = None
                result['actual_displayed_paragraph_sha256'] = None
                result['actual_display_unknown'] = row['condition'] == 'whole_pipeline'
                result['actual_grade'] = grade(cases[row['case_id']], row['candidates'], None, None, 'interrupted')
            results.append(result)
            event({'event': 'finished', 'ordinal': ordinal, 'result': result})
        receipt = {'schema_version': 1, 'protocol': plan['protocol'], 'plan_sha256': digest(plan),
                   'model_identity': identity or 'unknown', 'model_verification_error': unavailable,
                   'complete_record_set': len(results) == len(plan['rows']), 'unsigned': True,
                   'inference_calls': meter.calls, 'http_requests': meter.requests,
                   'elapsed_seconds': meter.clock() - meter.started,
                   'budget': plan['budget'], 'results': results, 'summary': summarize(results, judgments, plan),
                   'limitations': plan['limitations'], 'context_policy': CONTEXT,
                   'interpretation': 'Synthetic development evidence only. Completion does not imply improvement. Transport errors are not successful abstentions; fixed candidates bypass product guards.'}
        (output / 'report.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n')
        event({'event': 'completed', 'report_sha256': digest(receipt)})
        return receipt
    finally:
        journal.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    frozen = sub.add_parser('prepare', help='Freeze all inputs without inference or network access')
    frozen.add_argument('--model', required=True)
    frozen.add_argument('--output', type=Path, required=True)
    frozen.add_argument('--conditions', choices=CONDITIONS, nargs='+', required=True)
    frozen.add_argument('--cohorts', choices=list(COHORTS), nargs='+', default=list(COHORTS))
    frozen.add_argument('--algorithm', choices=['bm25', 'hybrid'], default='hybrid')
    frozen.add_argument('--max-calls', type=int, required=True)
    frozen.add_argument('--max-requests', type=int, required=True)
    frozen.add_argument('--max-seconds', type=float, required=True)
    frozen.add_argument('--call-timeout', type=float, required=True)
    run = sub.add_parser('execute', help='Explicit opt-in local inference, no downloads or substitution')
    run.add_argument('--plan', type=Path, required=True)
    run.add_argument('--output', type=Path, required=True)
    run.add_argument('--allow-local-inference', action='store_true', required=True)
    args = parser.parse_args()
    if args.command == 'prepare':
        budget = {k: getattr(args, k) for k in ('max_calls', 'max_requests', 'max_seconds', 'call_timeout')}
        plan = prepare(args.model, budget, args.algorithm, args.conditions, args.cohorts)
        with args.output.open('x', encoding='utf-8') as stream:
            json.dump(plan, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
        print(json.dumps({'prepared': str(args.output), 'plan_sha256': digest(plan), 'rows': len(plan['rows']),
                          'scheduled_rows': sum(r['scheduled'] for r in plan['rows']),
                          'context_admitted': sum(r['scheduled'] and r['context']['admitted'] for r in plan['rows']),
                          'inference_calls': 0}))
    else:
        report = execute(read_json(args.plan), args.output)
        print(json.dumps({'report': str(args.output / 'report.json'), 'inference_calls': report['inference_calls'],
                          'complete_record_set': report['complete_record_set']}))


if __name__ == '__main__':
    main()
