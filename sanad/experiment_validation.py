"""Bounded fixture and baseline validation for offline experiments."""
from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

from .validation import strict_json_loads

MAX_INPUT_BYTES = 2_000_000
FIXTURE_NAMES = ('corpus', 'evaluation', 'challenge')


def read_json(path: Path) -> tuple[bytes, dict]:
    raw = path.read_bytes()
    if len(raw) > MAX_INPUT_BYTES:
        raise ValueError(f'{path.name} exceeds the experiment input limit')
    value = strict_json_loads(raw)
    if not isinstance(value, dict):
        raise ValueError(f'{path.name} must contain a JSON object')
    return raw, value


def _text(value, label: str, maximum: int = 1000) -> None:
    if type(value) is not str or not value.strip() or len(value) > maximum:
        raise ValueError(f'{label} must be a nonempty bounded string')
    value.encode('utf-8')


def validate_fixtures(data: dict) -> None:
    corpus, evaluation, challenge = (data[name] for name in FIXTURE_NAMES)
    if corpus.get('synthetic') is not True or evaluation.get('synthetic') is not True:
        raise ValueError('Experiment corpus and evaluation must declare synthetic fixtures')
    for name in FIXTURE_NAMES:
        _text(data[name].get('name'), f'{name} name')
    _text(evaluation.get('limitations'), 'evaluation limitations', 4000)
    _text(challenge.get('note'), 'challenge limitations', 4000)
    documents = corpus.get('documents')
    if not isinstance(documents, list) or not 1 <= len(documents) <= 1000:
        raise ValueError('Experiment corpus must contain 1 to 1000 documents')
    ids = []
    for doc in documents:
        if not isinstance(doc, dict):
            raise ValueError('Corpus document must be an object')
        _text(doc.get('id'), 'document ID', 40)
        ids.append(doc['id'])
    if len(set(ids)) != len(ids):
        raise ValueError('Corpus document IDs must be unique')
    known = set(ids)
    for name, collection in [('evaluation', evaluation), ('challenge', challenge)]:
        cases = collection.get('cases')
        if not isinstance(cases, list) or not 1 <= len(cases) <= 10000:
            raise ValueError(f'{name} must contain 1 to 10000 cases')
        seen = set()
        for case in cases:
            if not isinstance(case, dict):
                raise ValueError('Fixture case must be an object')
            _text(case.get('id'), 'case ID', 100)
            _text(case.get('question'), 'question')
            if case['id'] in seen:
                raise ValueError(f'{name} contains duplicate case IDs')
            seen.add(case['id'])
            if name == 'challenge':
                _text(case.get('expectation'), 'probe expectation')
                if not re.fullmatch(r'[UPMX][0-9]{2}', case['id']):
                    raise ValueError('Review probe ID must identify a supported probe family')
                continue
            if case.get('language') not in {'ar', 'en'} or type(case.get('should_abstain')) is not bool:
                raise ValueError('Fixture language/abstention labels are invalid')
            expected = case.get('expected_ids')
            if not isinstance(expected, list) or any(type(doc) is not str or doc not in known for doc in expected) or len(set(expected)) != len(expected):
                raise ValueError('Expected IDs must uniquely reference corpus sources')
            category = case.get('category')
            if category not in {'supported', 'out_of_scope', 'unsupported_detail', 'injection'}:
                raise ValueError('Unknown authored fixture category')
            if (category == 'supported') != (not case['should_abstain']) or bool(expected) != (not case['should_abstain']):
                raise ValueError('Supported/negative labels contradict their expected source IDs')


@dataclass(frozen=True)
class FixtureSnapshot:
    root: Path
    data: dict
    hashes: dict[str, str]

    def assert_current(self) -> None:
        for name, digest in self.hashes.items():
            if hashlib.sha256((self.root / 'data' / f'{name}.json').read_bytes()).hexdigest() != digest:
                raise ValueError(f'{name} fixture changed during experiments; rerun from a stable snapshot')


def fixture_snapshot(root: Path) -> FixtureSnapshot:
    values = {name: read_json(root / 'data' / f'{name}.json') for name in FIXTURE_NAMES}
    data = {name: value for name, (_, value) in values.items()}
    validate_fixtures(data)
    return FixtureSnapshot(root, data, {name: hashlib.sha256(raw).hexdigest() for name, (raw, _) in values.items()})


def _count(value, maximum: int) -> None:
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError('Baseline counts must be bounded nonnegative integers, not booleans')


def validate_baseline(baseline: dict) -> None:
    json.dumps(baseline, allow_nan=False)
    if not isinstance(baseline.get('ablation'), dict) or set(baseline['ablation']) != {'raw_bm25', 'arabic_aware_bm25', 'character_trigram_tfidf', 'fused_hybrid'}:
        raise ValueError('Baseline must contain the four declared ablation methods')
    if not isinstance(baseline.get('engine'), dict) or set(baseline['engine']) != {'bm25', 'hybrid'}:
        raise ValueError('Baseline must contain both declared engine methods')
    if type(baseline.get('schema_version')) is not int or baseline['schema_version'] != 1:
        raise ValueError('Unknown baseline schema version')
    identities = baseline['identities']
    for key in ['corpus_sha256', 'evaluation_sha256', 'challenge_sha256']:
        if type(identities[key]) is not str or not re.fullmatch('[0-9a-f]{64}', identities[key]):
            raise ValueError('Baseline identity must be a SHA-256 hexadecimal digest')
    for name in ['document_ids', 'evaluation_ids', 'challenge_ids', 'supported_ids', 'unsupported_probe_ids']:
        ids = identities[name]
        if not isinstance(ids, list) or not ids or any(type(item) is not str or not item for item in ids) or len(set(ids)) != len(ids):
            raise ValueError('Baseline fixture IDs must be nonempty unique string lists')
    for method in baseline['ablation'].values():
        if not isinstance(method, dict) or set(method) != {'all', 'ar', 'en'}:
            raise ValueError('Baseline ablation must declare all/ar/en slices')
        for minimum in method.values():
            _count(minimum['total'], len(identities['supported_ids']))
            _count(minimum['min_recall_at_3_passed'], minimum['total'])
            _count(minimum['min_recall_at_1_passed'], minimum['min_recall_at_3_passed'])
            value = minimum['min_mrr_at_3']
            if type(value) not in {int, float} or not math.isfinite(value) or not 0 <= value <= 1:
                raise ValueError('Baseline MRR minimum must be a finite proportion')
        if method['all']['total'] != method['ar']['total'] + method['en']['total']:
            raise ValueError('Baseline language denominators must partition all supported cases')
    for method in baseline['engine'].values():
        if not isinstance(method, dict) or set(method) != {'authored', 'unsupported_probes'}:
            raise ValueError('Baseline must separate authored and unsupported expectations')
        for label, name in [('authored', 'evaluation_ids'), ('unsupported_probes', 'unsupported_probe_ids')]:
            minimum = method[label]
            for group in ['overall', 'by_category', 'by_language', 'by_category_language']:
                if not isinstance(minimum[group], dict):
                    raise ValueError('Baseline slice groups must be objects')
                slices = [minimum[group]] if group == 'overall' else minimum[group].values()
                for value in slices:
                    _count(value['total'], len(identities[name]))
                    _count(value['min_passed'], value['total'])
            required = minimum['required_pass_ids']
            if not isinstance(required, list) or any(type(item) is not str or item not in identities[name] for item in required) or len(set(required)) != len(required):
                raise ValueError('Required passing IDs must be a unique subset of the pinned cases')
            if len(required) != minimum['overall']['min_passed']:
                raise ValueError('Baseline required-pass IDs contradict its overall minimum')
