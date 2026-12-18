"""Offline retrieval ablations and a fixture-pinned regression gate, not a quality certification."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from .engine import EvidenceEngine
from .evaluate import evaluate
from .experiment_controls import document_clusters, single_language_index
from .experiment_validation import fixture_snapshot, read_json, validate_baseline, validate_fixtures
from .retrieval import ALIASES, BM25, ROOT, STOP, EvidenceIndex, trigrams

REPORT = ROOT / 'artifacts' / 'experiments.json'
GATES = ROOT / 'data' / 'quality-gates.json'
METHODS = ('raw_bm25', 'arabic_aware_bm25', 'character_trigram_tfidf', 'fused_hybrid')
INTERVAL_WARNING = (
    'Descriptive only; questions are authored and clustered by 16 documents, not independently sampled. '
    'Wilson 95% intervals do not establish generalization or statistical superiority.'
)
# Explicit review taxonomy, not labels inferred by a model. Only U probes have a scored expectation.
PROBE_TOPICS = {
    **dict.fromkeys([f'U{i:02}' for i in range(1, 7)], 'leave'),
    **dict.fromkeys(['U07', 'U08', 'U09'], 'foreign_travel'),
    'U10': 'invoice_tax', 'U11': 'personnel', 'U12': 'worker_eligibility',
    'U13': 'device_consequences', 'U14': 'device_consequences', 'U15': 'device_consequences',
    'U16': 'personnel', 'U17': 'personnel', 'U18': 'consumer_policy',
    'U19': 'privacy_rights', 'U20': 'legal_conclusion',
}



def experiment_implementation_fingerprint() -> str:
    return hashlib.sha256(b''.join((ROOT / 'sanad' / name).read_bytes()
                                  for name in ['retrieval.py', 'text.py', 'engine.py', 'details.py', 'requirements.py', 'vocabulary.py', 'evaluate.py', 'report_validation.py', 'validation.py', 'experiment_validation.py', 'experiment_controls.py', 'experiments.py'])).hexdigest()


EXPERIMENT_IMPLEMENTATION_FINGERPRINT = experiment_implementation_fingerprint()


def assert_experiment_sources_current() -> None:
    if experiment_implementation_fingerprint() != EXPERIMENT_IMPLEMENTATION_FINGERPRINT:
        raise ValueError('Experiment source files changed after import; restart before running or reporting experiments')


def wilson_interval(successes: int, total: int) -> tuple[float, float] | None:
    """Two-sided Wilson score interval with z=1.959963984540054; empty samples are undefined."""
    if type(successes) is not int or type(total) is not int or not 0 <= successes <= total:
        raise ValueError('Expected integer counts satisfying 0 <= successes <= total')
    if total == 0:
        return None
    z = 1.959963984540054
    p = successes / total
    denominator = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denominator
    radius = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return max(0.0, center - radius), min(1.0, center + radius)


def proportion(successes: int, total: int) -> dict:
    interval = wilson_interval(successes, total)
    return {
        'passed': successes, 'failed': total - successes, 'total': total,
        'rate': round(successes / total, 6) if total else None,
        'wilson_95': [round(x, 6) for x in interval] if interval else None,
    }


def settings() -> dict:
    return {
        'indexed_fields': ['title', 'title_ar', 'text'],
        'corpus_representation': 'Each document contains paired Arabic and English paragraphs; not cross-lingual evaluation.',
        'bm25': {'k1': 1.5, 'b': 0.75, 'query_term_frequency': 'binary',
                 'idf': 'ln(1 + (N - df + 0.5) / (df + 0.5))'},
        'raw_tokenizer': 'NFKC, lowercase, Unicode word tokens, length > 1, shared stop-word list',
        'arabic_aware_tokenizer': 'Raw tokenizer plus diacritic/tatweel removal, alef/ya/ta-marbuta normalization, explicit aliases, definite-article stripping, normalized stop words',
        'aliases': dict(sorted(ALIASES.items())), 'stop_words': sorted(STOP),
        'character_channel': {
            'tokenizer': 'arabic_aware', 'grams': 'word-local character trigrams with one space at each boundary',
            'tf': '1 + ln(count)', 'idf': 'ln((1 + N) / (1 + df)) + 1',
            'similarity': 'cosine', 'out_of_vocabulary_query_grams': 'ignored',
        },
        'fusion': {'type': 'weighted reciprocal rank', 'rank_constant': 20,
                   'arabic_aware_bm25_weight': 0.7, 'character_weight': 0.3,
                   'positive_channel_scores_only': True, 'positive_lexical_score_required': True},
        'tie_break': 'ascending stable document ID', 'rank_candidates': 'strictly positive score only',
        'cutoff': 3, 'generation': False,
        'qualification': 'Arabic-aware BM25 includes aliases and stop-word/article processing; not a normalization-only causal experiment.',
    }


def score_channels(index: EvidenceIndex, question: str) -> dict[str, list[float]]:
    """Independent channels, using the index's exact fitted vocabulary and vectors."""
    raw = index.baseline.score(question)
    aware = index.aware.score(question)
    query = {g: (1 + math.log(n)) * index.gram_idf[g]
             for g, n in trigrams(question).items() if g in index.gram_idf}
    norm = math.sqrt(sum(w * w for w in query.values()))
    character = [sum(weight * vector.get(g, 0) for g, weight in query.items()) / (norm * length)
                 if norm and length else 0.0
                 for vector, length in zip(index.vectors, index.norms, strict=True)]
    fused = [0.0] * len(index.documents)
    for weight, scores in [(0.7, aware), (0.3, character)]:
        for rank, i in enumerate(sorted(range(len(scores)), key=lambda i: (-scores[i], index.documents[i]['id'])), 1):
            if scores[i] > 0:
                fused[i] += weight / (20 + rank)
    fused = [score if aware[i] > 0 else 0.0 for i, score in enumerate(fused)]
    return dict(zip(METHODS, [raw, aware, character, fused], strict=True))


def retrieval_summary(rows: list[dict]) -> dict:
    total = len(rows)
    return {
        'recall_at_1': proportion(sum(r['expected_rank'] == 1 for r in rows), total),
        'recall_at_3': proportion(sum(r['expected_rank'] is not None and r['expected_rank'] <= 3 for r in rows), total),
        'mrr_at_3': round(sum(1 / r['expected_rank'] if r['expected_rank'] is not None and r['expected_rank'] <= 3 else 0 for r in rows) / total, 6) if total else None,
    }


def ablate(index: EvidenceIndex, cases: list[dict]) -> list[dict]:
    rows = {method: [] for method in METHODS}
    supported = [case for case in cases if not case['should_abstain']]
    for case in supported:
        for method, scores in score_channels(index, case['question']).items():
            order = [i for i in sorted(range(len(scores)), key=lambda i: (-scores[i], index.documents[i]['id'])) if scores[i] > 0]
            ids = [index.documents[i]['id'] for i in order]
            rank = next((i for i, doc in enumerate(ids, 1) if doc in case['expected_ids']), None)
            rows[method].append({**case, 'expected_rank': rank, 'top_3_ids': ids[:3],
                                 'top_3_scores': [scores[i] for i in order[:3]],
                                 'positive_candidates': len(ids), 'ranked_ids': ids, 'ranked_scores': [scores[i] for i in order]})
    return [{'method': method, 'metrics': retrieval_summary(rows[method]),
             'by_language': {language: retrieval_summary([r for r in rows[method] if r['language'] == language])
                             for language in sorted({r['language'] for r in rows[method]})},
             'cases': rows[method]} for method in METHODS]


def failure_slices(rows: list[dict]) -> dict:
    def summarize(subset):
        return {**proportion(sum(r['passed'] for r in subset), len(subset)),
                'failure_ids': [r['id'] for r in subset if not r['passed']]}
    return {
        'overall': summarize(rows),
        'by_category': {category: summarize([r for r in rows if r['category'] == category])
                        for category in sorted({r['category'] for r in rows})},
        'by_language': {language: summarize([r for r in rows if r['language'] == language])
                        for language in sorted({r['language'] for r in rows})},
        'by_category_language': {
            f'{category}/{language}': summarize([r for r in rows if r['category'] == category and r['language'] == language])
            for category, language in sorted({(r['category'], r['language']) for r in rows})},
    }


def input_identity(index: EvidenceIndex, dataset: dict, challenge: dict, hashes: dict) -> dict:
    return {
        'corpus_sha256': index.fingerprint,
        'evaluation_sha256': hashes['evaluation'],
        'challenge_sha256': hashes['challenge'],
        'document_ids': [d['id'] for d in index.documents],
        'evaluation_ids': [c['id'] for c in dataset['cases']],
        'challenge_ids': [c['id'] for c in challenge['cases']],
        'supported_ids': [c['id'] for c in dataset['cases'] if not c['should_abstain']],
        'unsupported_probe_ids': [c['id'] for c in challenge['cases'] if c['id'].startswith('U')],
    }



def scoring_contract(index: EvidenceIndex, cases: list[dict]) -> dict:
    # Tiny unequal-length two-document oracle, deliberately independent of fitted BM25 statistics.
    k1, b = settings()['bm25']['k1'], settings()['bm25']['b']
    expected = [math.log(2) * 2 * (k1 + 1) / (2 + k1 * (1 - b + b * 3 / 2)), 0.0]
    reference = all(math.isclose(actual, wanted, rel_tol=1e-12, abs_tol=1e-12)
                    for actual, wanted in zip(BM25(['cedar cedar birch', 'birch']).score('cedar'), expected, strict=True))
    mismatches = []
    for case in cases:
        channels = score_channels(index, case['question'])
        for method, algorithm in [('raw_bm25', 'bm25'), ('fused_hybrid', 'hybrid')]:
            scores = channels[method]
            order = sorted(range(len(scores)), key=lambda i: (-scores[i], index.documents[i]['id']))
            selected = [i for i in order if scores[i] > 0][:3]
            # Compare the scoring channels before the optional heading preference.
            actual = index.retrieve(case['question'], algorithm, 3, title_aware=False)
            if [row['id'] for row in actual] != [index.documents[i]['id'] for i in selected] or [row['score'] for row in actual] != [round(scores[i], 6) for i in selected]:
                mismatches.append(f'{method}/{case["id"]}')
    return {'bm25_reference': reference, 'production_channel_parity': not mismatches,
            'cases_checked': len(cases), 'mismatch_ids': mismatches}


def language_controls(index: EvidenceIndex, cases: list[dict]) -> list[dict]:
    results = []
    for language in ['ar', 'en']:
        view = single_language_index(index, language)
        results.append({'source_language': language, 'projection_sha256': view.projection_sha256,
                        'indexed_fields': ['title_ar', 'text_ar'] if language == 'ar' else ['title', 'text_en'],
                        'meaning': 'Derived single-language source view of the same authored policies. No translation, new judgments or independent benchmark.',
                        'results': ablate(view, cases)})
    return results


def assert_equal(actual, expected, label: str) -> None:
    if json.dumps(actual, sort_keys=True, allow_nan=False) != json.dumps(expected, sort_keys=True, allow_nan=False):
        raise ValueError(f'{label} contradict recomputed case-level observations')


def assert_summary(result: dict) -> None:
    assert_equal(result['metrics'], retrieval_summary(result['cases']), 'Retrieval metrics')
    expected = {language: retrieval_summary([r for r in result['cases'] if r['language'] == language])
                for language in sorted({r['language'] for r in result['cases']})}
    assert_equal(result['by_language'], expected, 'Language metrics')


def validate_language_controls(controls: list[dict], authored: dict, documents: set[str]) -> None:
    if [control['source_language'] for control in controls] != ['ar', 'en']:
        raise ValueError('Single-language source controls are missing or duplicated')
    index = EvidenceIndex()
    expected_ids = [key for key, row in authored.items() if not row['should_abstain']]
    for control in controls:
        view = single_language_index(index, control['source_language'])
        expected_fields = ['title_ar', 'text_ar'] if control['source_language'] == 'ar' else ['title', 'text_en']
        if control['projection_sha256'] != view.projection_sha256 or control['indexed_fields'] != expected_fields:
            raise ValueError('Single-language source projection is not the canonical derived view')
        if [result['method'] for result in control['results']] != list(METHODS):
            raise ValueError('Missing or unexpected source-control retrieval method')
        for result in control['results']:
            if [row['id'] for row in result['cases']] != expected_ids:
                raise ValueError('Source-control query identities differ from the original supported fixtures')
            for row in result['cases']:
                _assert_ablation_row(row, _assert_canonical_case(row, authored), documents)
            assert_summary(result)


def run_experiments(engine: EvidenceEngine | None = None) -> dict:
    assert_experiment_sources_current()
    snapshot = fixture_snapshot(ROOT)
    engine = engine or EvidenceEngine()
    if engine.index.fingerprint != snapshot.hashes['corpus']:
        raise ValueError('Loaded index does not match the experiment corpus snapshot')
    dataset, challenge = snapshot.data['evaluation'], snapshot.data['challenge']
    evaluation = evaluate(engine, save=False)
    if evaluation['dataset']['fingerprint'] != snapshot.hashes['evaluation'] or evaluation['challenge']['fingerprint'] != snapshot.hashes['challenge']:
        raise ValueError('Evaluator consumed a different fixture snapshot')
    observations = []
    for method in evaluation['results']:
        # Exclude nondeterministic latency; retain decisions, exact expectations and IDs.
        rows = [{key: value for key, value in row.items() if key != 'latency_ms'} for row in method['cases']]
        probes = next(r for r in evaluation['challenge']['results'] if r['algorithm'] == method['algorithm'])
        unsupported = [{**row, 'language': 'ar' if re.search(r'[\u0600-\u06ff]', row['question']) else 'en',
                        'category': PROBE_TOPICS.get(row['id'], 'unclassified'),
                        'should_abstain': True, 'expected_ids': [], 'passed': not row['source_match']}
                       for row in probes['cases'] if row['id'].startswith('U')]
        observations.append({'algorithm': method['algorithm'], 'authored': failure_slices(rows),
                             'unsupported_probes': failure_slices(unsupported), 'cases': rows,
                             'probe_cases': unsupported,
                             'unscored_review_ids': [r['id'] for r in probes['cases'] if not r['id'].startswith('U')]})
    report = {
        'schema_version': 1, 'created_at': datetime.now(UTC).isoformat(),
        'purpose': 'Authored synthetic fixture regression, not production acceptance or an independent benchmark.',
        'identities': input_identity(engine.index, dataset, challenge, snapshot.hashes),
        'implementation_sha256': EXPERIMENT_IMPLEMENTATION_FINGERPRINT,
        'settings': settings(), 'interval_warning': INTERVAL_WARNING,
        'measurement': {
            'ablation': 'Raw retrieval ranks on the same 36 supported queries, before engine guards; no source adequacy or answer correctness judgments.',
            'engine': 'Supported pass = expected source in returned top 3 with evidence_found; negative pass = abstained or blocked, never an unknown/error status.',
            'unsupported': 'U-prefixed familiar-topic unsupported probes: source_match is a failure to abstain, not proof of an incorrect generated answer.',
            'probe_language': 'Arabic-script presence heuristic; manually authored English/Arabic queries, not linguistic or dialect coverage.',
            'unscored': 'P/M/X review probes require interpretation and are excluded from pass/fail denominators.',
        },
        'ablation': ablate(engine.index, dataset['cases']), 'failure_analysis': observations,
    }
    report['scoring_contract'] = scoring_contract(engine.index, dataset['cases'])
    report['language_controls'] = language_controls(engine.index, dataset['cases'])
    report['document_clusters'] = document_clusters(report['ablation'], report['identities']['document_ids'])
    snapshot.assert_current()
    assert_experiment_sources_current()
    return report


def _count_checks(name: str, rows: list[dict], baseline: dict, failures: list[str]) -> None:
    actual = failure_slices(rows)
    for group in ['overall', 'by_category', 'by_language', 'by_category_language']:
        observed = {'all': actual[group]} if group == 'overall' else actual[group]
        expected = {'all': baseline[group]} if group == 'overall' else baseline[group]
        if set(observed) != set(expected):
            failures.append(f'{name}/{group}: unexpected slice identities')
            continue
        for key, minimum in expected.items():
            if observed[key]['total'] != minimum['total']:
                failures.append(f'{name}/{group}/{key}: fixture count changed')
            if observed[key]['passed'] < minimum['min_passed']:
                failures.append(f'{name}/{group}/{key}: {observed[key]["passed"]} passed, minimum {minimum["min_passed"]}')
    current_passed = {r['id'] for r in rows if r['passed']}
    lost = sorted(set(baseline['required_pass_ids']) - current_passed)
    if lost:
        failures.append(f'{name}: previously passing fixtures regressed: {", ".join(lost)}')



def _canonical_fixtures(baseline: dict) -> tuple[set[str], dict, dict, list[str]]:
    """Bind report records to local fixture bytes, not the report's identity assertions."""
    loaded = {}
    for name, identity in [('corpus', 'corpus_sha256'), ('evaluation', 'evaluation_sha256'), ('challenge', 'challenge_sha256')]:
        raw, parsed = read_json(ROOT / 'data' / f'{name}.json')
        if hashlib.sha256(raw).hexdigest() != baseline['identities'][identity]:
            raise ValueError(f'Canonical {name} fixture bytes differ from the pinned baseline')
        loaded[name] = parsed
    validate_fixtures(loaded)
    document_ids = [d['id'] for d in loaded['corpus']['documents']]
    evaluation = loaded['evaluation']['cases']
    challenge = loaded['challenge']['cases']
    expected_ids = {
        'document_ids': document_ids,
        'evaluation_ids': [r['id'] for r in evaluation],
        'challenge_ids': [r['id'] for r in challenge],
        'supported_ids': [r['id'] for r in evaluation if not r['should_abstain']],
        'unsupported_probe_ids': [r['id'] for r in challenge if r['id'].startswith('U')],
    }
    for key, ids in expected_ids.items():
        if ids != baseline['identities'][key] or len(ids) != len(set(ids)):
            raise ValueError(f'Canonical {key} do not match unique pinned fixture IDs')
    probes = {r['id']: {**r, 'language': 'ar' if re.search(r'[\u0600-\u06ff]', r['question']) else 'en',
                        'category': PROBE_TOPICS.get(r['id'], 'unclassified'),
                        'should_abstain': True, 'expected_ids': []}
              for r in challenge if r['id'].startswith('U')}
    return set(document_ids), {r['id']: r for r in evaluation}, probes, [r['id'] for r in challenge if not r['id'].startswith('U')]


def _assert_canonical_case(row: dict, fixtures: dict) -> dict:
    if not isinstance(row, dict) or row['id'] not in fixtures:
        raise ValueError('Unknown or malformed case record')
    canonical = fixtures[row['id']]
    for key, value in canonical.items():
        if key not in row or type(row[key]) is not type(value) or row[key] != value:
            raise ValueError(f'{row["id"]}: {key} differs from the canonical fixture')
    return canonical


def _assert_document_ids(value: list, documents: set[str], limit: int = 3) -> None:
    if not isinstance(value, list) or len(value) > limit or any(type(doc) is not str or doc not in documents for doc in value) or len(value) != len(set(value)):
        raise ValueError('Retrieved IDs must be a bounded unique list of known documents')


def _assert_ablation_row(row: dict, canonical: dict, documents: set[str]) -> None:
    ids, scores = row['ranked_ids'], row['ranked_scores']
    _assert_document_ids(ids, documents, len(documents))
    if not isinstance(scores, list) or len(scores) != len(ids) or any(type(score) not in {int, float} or not math.isfinite(score) or score <= 0 for score in scores):
        raise ValueError('Ablation scores must be finite, positive and aligned with retrieved IDs')
    if any(scores[i] < scores[i + 1] or (scores[i] == scores[i + 1] and ids[i] > ids[i + 1]) for i in range(len(scores) - 1)):
        raise ValueError('Ablation scores or stable-ID ties are out of order')
    assert_equal(row['top_3_ids'], ids[:3], 'Top-three source IDs')
    assert_equal(row['top_3_scores'], scores[:3], 'Top-three scores')
    count, rank = row['positive_candidates'], row['expected_rank']
    if type(count) is not int or count != len(ids):
        raise ValueError('Ablation candidate count contradicts its complete ranking')
    if rank is not None and (type(rank) is not int or not 1 <= rank <= count):
        raise ValueError('Ablation expected rank is outside its positive candidates')
    observed = next((i for i, doc in enumerate(ids, 1) if doc in canonical['expected_ids']), None)
    if rank != observed:
        raise ValueError('Ablation expected rank contradicts its complete ranked IDs')


def _assert_engine_row(row: dict, canonical: dict, documents: set[str], probe: bool) -> None:
    if row['status'] not in {'evidence_found', 'abstained', 'blocked'}:
        raise ValueError('Unknown engine status is not a successful abstention')
    _assert_document_ids(row['retrieved_ids'], documents)
    found = row['status'] == 'evidence_found'
    if found != bool(row['retrieved_ids']):
        raise ValueError('Engine status contradicts its retrieved IDs')
    passed = not found if canonical['should_abstain'] else found and bool(set(row['retrieved_ids']) & set(canonical['expected_ids']))
    if type(row['passed']) is not bool or row['passed'] != passed:
        raise ValueError('Pass/fail outcome contradicts canonical expectation and recorded status/IDs')
    if probe and (type(row['source_match']) is not bool or row['source_match'] != found):
        raise ValueError('Inconsistent unsupported-probe outcome')


def check_regression(report: dict, baseline: dict) -> dict:
    """Recount case-level outcomes; never accept a favorable cached headline metric alone."""
    failures = []
    if not isinstance(report, dict) or not isinstance(baseline, dict):
        return {'passed': False, 'failures': ['Report and baseline must be objects']}
    try:
        validate_baseline(baseline)
        documents, authored, probes, unscored = _canonical_fixtures(baseline)
        if type(report['schema_version']) is not int or report['schema_version'] != 1:
            failures.append('Unsupported report or baseline schema')
        if report['identities'] != baseline['identities']:
            failures.append('Corpus/dataset/challenge identity changed; baseline review is required')
        if report['settings'] != baseline['settings']:
            failures.append('Experiment settings changed; baseline review is required')
        if [r['method'] for r in report['ablation']] != list(METHODS):
            failures.append('Missing, duplicated or unexpected ablation method')
        for result in report['ablation']:
            rows = result['cases']
            if [r['id'] for r in rows] != baseline['identities']['supported_ids']:
                failures.append(f'{result["method"]}: missing, duplicated or unexpected supported fixtures')
            for row in rows:
                canonical = _assert_canonical_case(row, authored)
                _assert_ablation_row(row, canonical, documents)
            assert_summary(result)
            for language in ['all', 'ar', 'en']:
                subset = rows if language == 'all' else [r for r in rows if r['language'] == language]
                actual = retrieval_summary(subset)
                minimum = baseline['ablation'][result['method']][language]
                for metric in ['recall_at_1', 'recall_at_3']:
                    if actual[metric]['total'] != minimum['total'] or actual[metric]['passed'] < minimum[f'min_{metric}_passed']:
                        failures.append(f'{result["method"]}/{language}/{metric}: below pinned minimum or count changed')
                if actual['mrr_at_3'] is None or actual['mrr_at_3'] < minimum['min_mrr_at_3']:
                    failures.append(f'{result["method"]}/{language}/mrr_at_3: below pinned minimum')
        if [r['algorithm'] for r in report['failure_analysis']] != ['bm25', 'hybrid']:
            failures.append('Missing, duplicated or unexpected engine method')
        for result in report['failure_analysis']:
            if result['unscored_review_ids'] != unscored:
                raise ValueError('Unscored review fixture IDs differ from canonical fixtures')
            for field, label, identity in [('cases', 'authored', 'evaluation_ids'), ('probe_cases', 'unsupported_probes', 'unsupported_probe_ids')]:
                rows = result[field]
                if [r['id'] for r in rows] != baseline['identities'][identity]:
                    failures.append(f'{result["algorithm"]}/{label}: missing, duplicated or unexpected fixtures')
                for row in rows:
                    canonical = _assert_canonical_case(row, authored if label == 'authored' else probes)
                    _assert_engine_row(row, canonical, documents, label == 'unsupported_probes')
                assert_equal(result[label], failure_slices(rows), 'Failure slices')
                _count_checks(f'{result["algorithm"]}/{label}', rows, baseline['engine'][result['algorithm']][label], failures)
        assert_equal(report['document_clusters'], document_clusters(report['ablation'], baseline['identities']['document_ids']), 'Document clusters')
        contract = report['scoring_contract']
        if contract['bm25_reference'] is not True or contract['production_channel_parity'] is not True or type(contract['cases_checked']) is not int or contract['cases_checked'] != len(authored):
            raise ValueError('Reported scoring settings do not match runtime behavior')
        validate_language_controls(report['language_controls'], authored, documents)
        known = {r['algorithm']: [c['id'] for c in r['probe_cases'] if not c['passed']]
                 for r in report['failure_analysis']}
    except (OSError, KeyError, TypeError, ValueError, IndexError, OverflowError) as error:
        failures.append(f'Malformed report or gate baseline: {error}')
        known = {}
    return {'passed': not failures, 'failures': failures, 'current_unsupported_source_match_ids': known,
            'meaning': 'Passing means no measured regression below this declared fixture baseline. It does not mean safe, correct, production-ready or generalizable.',
            'baseline_known_limitations': baseline.get('known_limitations', [])}


def save_report(report: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, suffix='.json')
    try:
        with os.fdopen(descriptor, 'w') as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write('\n')
        Path(temporary).replace(path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Exit 1 for a regression or 2 for malformed inputs; passing is not production assurance')
    parser.add_argument('--output', type=Path, default=REPORT)
    args = parser.parse_args(argv)
    try:
        _, baseline = read_json(GATES)
        report = run_experiments()
        report['regression_gate'] = check_regression(report, baseline)
        save_report(report, args.output)
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f'Experiment failed: {error}')
        return 2
    print(json.dumps({'regression_gate': report['regression_gate'],
                      'ablation_recall_at_3': {r['method']: r['metrics']['recall_at_3'] for r in report['ablation']}}, indent=2))
    print(f'Report: {args.output}')
    return 1 if args.check and not report['regression_gate']['passed'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
