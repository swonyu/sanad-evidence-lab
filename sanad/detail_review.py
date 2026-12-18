"""Print the additional synthetic development sets as a reproducible review."""
from __future__ import annotations

import csv
from collections import Counter

from .engine import EvidenceEngine
from .report_validation import outcome
from .retrieval import ROOT

CASES = ROOT / 'data' / 'detail_checks.tsv'
REGRESSION = ROOT / 'data' / 'detail_regression.tsv'


def load_cases() -> list[dict]:
    """Reuse the original labels. The later file also includes reasons."""
    with CASES.open(encoding='utf-8', newline='') as stream:
        cases = list(csv.DictReader(stream, delimiter='\t'))
    with REGRESSION.open(encoding='utf-8', newline='') as stream:
        cases.extend(dict(row, set='C') for row in csv.DictReader(stream, delimiter='\t'))
    if (Counter(c['set'] for c in cases) != {'A': 64, 'B': 64, 'C': 64}
            or len({case['question'] for case in cases}) != len(cases)):
        raise ValueError('Expected three sets of 64 distinct questions')
    return cases


def render() -> str:
    engine = EvidenceEngine()
    sources = {d['id'] for d in engine.index.documents}
    cases = load_cases()
    rows = []
    for case in cases:
        for method in ('bm25', 'hybrid'):
            result = engine.query(case['question'], algorithm=method, top_k=3, generate=False)
            ids, _, _ = outcome(result, sources)
            if result['trace']['query_language'] != case['language'] or result['status'] == 'blocked':
                raise ValueError('Unexpected language or blocked development question')
            rows.append((case, method, ids))
    headings = [
        '# Additional development questions',
        '',
        'Each set uses the same 16 fictional policies. Every policy has one question with an expected '
        'source and one missing detail in each language. All three sets informed development. '
        'One question in set B also appears in the main evaluation. Read the sets separately.',
        '',
        'A source hit means the expected policy appears among the first three selected passages. '
        'It can still omit a requested fact. A false match means the search selected a passage where '
        'the question required abstention. Inspection links do not count as selections.',
        '',
        'Run `python3 -m sanad.detail_review` to reproduce these tables from '
        '[sets A and B](../data/detail_checks.tsv) and [set C](../data/detail_regression.tsv). '
        'Set C includes a reason for each label. No model is used.',
        '',
        '| Set | Method | Language | Expected first | Source hits | False matches |',
        '| :--- | :--- | :--- | ---: | ---: | ---: |',
    ]
    for name in ('A', 'B', 'C'):
        for method in ('bm25', 'hybrid'):
            for lang in ('en', 'ar'):
                group = [(c['expected_source'], ids) for c, m, ids in rows
                         if c['set'] == name and m == method and c['language'] == lang]
                if Counter(k for k, _ in group) != {**dict.fromkeys(sources, 1), '-': len(sources)}:
                    raise ValueError('Each language needs one source hit target per policy and as many negatives')
                first = sum(ids[:1] == [k] for k, ids in group)
                hits = sum(k in ids for k, ids in group)
                false = sum(bool(ids) for k, ids in group if k == '-')
                headings.append(f'| {name} | {method} | {lang} | {first}/16 | {hits}/16 | {false}/16 |')
    lines = [*headings, '', '## Individual selections', '',
             'Each cell lists selected IDs in display order. A dash means no source. '
             'Bold entries mark a missing expected source or a false match.', '',
             '| Set | Question | Expected | BM25 | Hybrid |',
             '| :--- | :--- | :--- | :--- | :--- |']
    for case, baseline, hybrid in zip(cases, rows[::2], rows[1::2], strict=True):
        expected = case['expected_source']
        cells = []
        for _, _, ids in (baseline, hybrid):
            shown = ', '.join(ids) or '-'
            passed = not ids if expected == '-' else expected in ids
            cells.append(shown if passed else f'**{shown}**')
        lines.append(f"| {case['set']} | {case['question']} | {expected} | {cells[0]} | {cells[1]} |")
    return '\n'.join(lines)


if __name__ == '__main__':
    print(render())
