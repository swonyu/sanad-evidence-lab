"""Print the additional synthetic development sets as a reproducible review."""
from __future__ import annotations

import csv
from collections import Counter

from .engine import EvidenceEngine
from .report_validation import outcome
from .retrieval import ROOT

CASES = ROOT / 'data' / 'detail_checks.tsv'
REGRESSION = ROOT / 'data' / 'detail_regression.tsv'
DEPTH = ROOT / 'data' / 'detail_depth.tsv'
CONTEXT = ROOT / 'data' / 'detail_context.tsv'
FOLLOWUP = ROOT / 'data' / 'detail_followup.tsv'
TRANSFER = ROOT / 'data' / 'detail_transfer.tsv'
GROUPS = {'A': 16, 'B': 16, 'C': 16, 'D': 8, 'E': 16, 'F': 16, 'G': 8}  # positives per language


def load_cases() -> list[dict]:
    """Keep the original labels. Sets C, E, F and G also include reasons."""
    with CASES.open(encoding='utf-8', newline='') as stream:
        cases = list(csv.DictReader(stream, delimiter='\t'))
    for group, path in (('C', REGRESSION), ('D', DEPTH), ('E', CONTEXT), ('F', FOLLOWUP), ('G', TRANSFER)):
        with path.open(encoding='utf-8', newline='') as stream:
            cases.extend(dict(row, set=group) for row in csv.DictReader(stream, delimiter='\t'))
    if (Counter(c['set'] for c in cases) != {name: 4 * n for name, n in GROUPS.items()}
            or len({case['question'] for case in cases}) != len(cases)):
        raise ValueError('Expected distinct questions in sets A to G')
    return cases


def first_pass(engine: EvidenceEngine, cases: list[dict], sources: set[str]) -> list[str]:
    """Separate the initial ranking from the end-to-end result at k=1."""
    rows = []
    for name, size in GROUPS.items():
        for language in ('en', 'ar'):
            fusion = ranked = selected = false = 0
            for case in cases:
                if case['set'] != name or case['language'] != language:
                    continue
                question, expected = case['question'], case['expected_source']
                result = engine.query(question, top_k=1)
                ids, _, _ = outcome(result, sources)
                if result['status'] == 'blocked' or len(ids) > 1:
                    raise ValueError('Unexpected one-candidate result')
                if expected == '-':
                    false += bool(ids)
                    continue
                raw = engine.index.retrieve(question, top_k=1, title_aware=False)
                actual = engine.index.retrieve(question, top_k=1)
                fusion += bool(raw) and raw[0]['id'] == expected
                ranked += bool(actual) and actual[0]['id'] == expected
                selected += ids == [expected]
            counts = ' | '.join(f'{n}/{size}' for n in (fusion, ranked, selected, false))
            rows.append(f'| {name} | {language} | {counts} |')
    return rows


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
        'All seven sets informed development. Sets A, B, C, E and F have 64 questions each. '
        'Sets D and G each have eight source questions and eight missing details per language. '
        'Set G asks one question per policy in each language. One question in set B also appears '
        'in the main evaluation. Read the sets separately.',
        '',
        'Run `python3 -m sanad.detail_review` to reproduce these tables from '
        '[sets A and B](../data/detail_checks.tsv), [set C](../data/detail_regression.tsv), '
        '[set D](../data/detail_depth.tsv), [set E](../data/detail_context.tsv), '
        '[set F](../data/detail_followup.tsv) and [set G](../data/detail_transfer.tsv). '
        'Sets C, E, F and G include label reasons. No model is used.',
        '',
        'Set E first scored 42/64 with one candidate per search. The engine selected the '
        'expected source in 21/32 cases and correctly withheld evidence in 21/32. '
        'Set F first scored 47/64 at the same cutoff, with 24/32 exact selections and 23/32 '
        'correct abstentions. At cutoffs of three and five it scored 45/64 because two answers '
        'included a second, unrelated citation.',
        '',
        'Set G first scored 24/32 with one candidate. It returned the expected source alone in '
        '14/16 cases and correctly withheld evidence in 10/16. With three or five candidates, '
        'an extra citation reduced the score to 23/32. Those errors guided further changes. '
        'The tables below show current results on the same questions.',
        '',
        '## Hybrid search with one candidate',
        '',
        'The first two counts use the original question before filtering. They compare the '
        'original fusion order with the order after checking policy titles. The last two counts '
        'include the detail checks and any retry, still limited to one candidate per search.',
        '',
        '| Set | Language | Fusion first | With titles first | Expected source selected | False matches |',
        '| :--- | :--- | ---: | ---: | ---: | ---: |',
        *first_pass(engine, cases, sources),
        '',
        '## Search with up to three candidates',
        '',
        'A source hit means the expected policy appears among the first three selected passages. '
        'It can still omit a requested fact. A false match means the search selected a passage where '
        'the question required abstention. Inspection links do not count as selections.',
        '',
        '| Set | Method | Language | Expected first | Source hits | False matches |',
        '| :--- | :--- | :--- | ---: | ---: | ---: |',
    ]
    for name, size in GROUPS.items():
        for method in ('bm25', 'hybrid'):
            for lang in ('en', 'ar'):
                group = [(c['expected_source'], ids) for c, m, ids in rows
                         if c['set'] == name and m == method and c['language'] == lang]
                labels = Counter(k for k, _ in group)
                if (labels.pop('-', 0) != size or len(labels) != size or not labels.keys() <= sources
                        or any(n != 1 for n in labels.values())):
                    raise ValueError('Each language needs distinct policies and as many negatives')
                first = sum(ids[:1] == [k] for k, ids in group)
                hits = sum(k in ids for k, ids in group)
                false = sum(bool(ids) for k, ids in group if k == '-')
                headings.append(f'| {name} | {method} | {lang} | {first}/{size} | {hits}/{size} | {false}/{size} |')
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
