"""Risk-based v0.3 experiment reviews beyond the earlier gate consistency tests."""
import copy
import hashlib
import json
import math
import os
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from sanad.experiment_controls import document_clusters, single_language_index
from sanad.experiment_validation import fixture_snapshot, read_json, validate_fixtures
from sanad.experiments import (
    GATES,
    _assert_ablation_row,
    check_regression,
    run_experiments,
    save_report,
    score_channels,
    scoring_contract,
)
from sanad.retrieval import BM25, ROOT, EvidenceIndex


class CanonicalFixtureReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snapshot = fixture_snapshot(ROOT)

    def test_fixture_reader_rejects_ambiguous_or_unbounded_json(self):
        invalid = [b'{"cases": [], "cases": [1]}', b'{"x": NaN}', b'{"x": 1e999}',
                   b'{"x": "\\ud800"}', b'[]', b'{' + b' ' * 2_000_000 + b'}']
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'fixture.json'
            for raw in invalid:
                with self.subTest(raw=raw[:50]):
                    path.write_bytes(raw)
                    with self.assertRaises(ValueError):
                        read_json(path)

    def test_fixture_labels_and_references_are_validated_before_measurement(self):
        for mutation in [dict(should_abstain=True), dict(expected_ids=[]), dict(expected_ids=['NO-SOURCE']),
                         dict(expected_ids=['SEC-01', 'SEC-01']), dict(language='fr'), dict(category='unknown'),
                         dict(question=''), dict(question='x' * 1001), dict(should_abstain=0)]:
            with self.subTest(mutation=mutation):
                data = copy.deepcopy(self.snapshot.data)
                data['evaluation']['cases'][0].update(mutation)
                with self.assertRaises(ValueError):
                    validate_fixtures(data)
        data = copy.deepcopy(self.snapshot.data)
        data['evaluation']['cases'].append(data['evaluation']['cases'][0])
        with self.assertRaises(ValueError):
            validate_fixtures(data)

    def test_probe_expectations_and_synthetic_scope_are_required(self):
        for family, field, value in [('evaluation', 'synthetic', False), ('challenge', 'note', '')]:
            data = copy.deepcopy(self.snapshot.data)
            data[family][field] = value
            with self.assertRaises(ValueError):
                validate_fixtures(data)
        data = copy.deepcopy(self.snapshot.data)
        data['challenge']['cases'][0]['expectation'] = None
        with self.assertRaises(ValueError):
            validate_fixtures(data)

    def test_snapshot_detects_post_capture_drift(self):
        original = Path.read_bytes
        def drift(path):
            raw = original(path)
            return raw + b' ' if path == ROOT / 'data' / 'challenge.json' else raw
        with patch.object(Path, 'read_bytes', drift), self.assertRaisesRegex(ValueError, 'changed during'):
            self.snapshot.assert_current()

    def test_run_rejects_an_evaluator_using_different_input_bytes(self):
        from sanad.experiments import evaluate
        original = evaluate
        def mismatched(*args, **kwargs):
            result = original(*args, **kwargs)
            result['dataset']['fingerprint'] = 'different'
            return result
        with patch('sanad.experiments.evaluate', side_effect=mismatched), self.assertRaisesRegex(ValueError, 'different fixture snapshot'):
            run_experiments()

    def test_run_rejects_data_change_after_evaluation(self):
        from sanad.experiments import evaluate
        original_read = Path.read_bytes
        changed = False
        def reading(path):
            raw = original_read(path)
            return raw + b' ' if changed and path == ROOT / 'data' / 'evaluation.json' else raw
        def measured(*args, **kwargs):
            nonlocal changed
            result = evaluate(*args, **kwargs)
            changed = True
            return result
        with patch.object(Path, 'read_bytes', reading), patch('sanad.experiments.evaluate', side_effect=measured), self.assertRaisesRegex(ValueError, 'changed during'):
            run_experiments()


class RetrievalMathReviewTests(unittest.TestCase):
    def test_independent_unequal_length_bm25_reference(self):
        model = BM25(['cedar cedar birch', 'cedar', 'birch spruce spruce spruce'])
        # Three documents, average length 8/3, each query word has df=2.
        idf = math.log(1.6)
        expected = [idf * (2 * 2.5 / (2 + 1.5 * (.25 + .75 * 3 / (8 / 3)))
                           + 1 * 2.5 / (1 + 1.5 * (.25 + .75 * 3 / (8 / 3)))),
                    idf * 2.5 / (1 + 1.5 * (.25 + .75 / (8 / 3))),
                    idf * 2.5 / (1 + 1.5 * (.25 + .75 * 4 / (8 / 3)))]
        for actual, wanted in zip(model.score('cedar birch'), expected, strict=True):
            self.assertAlmostEqual(actual, wanted, places=12)
        self.assertEqual(model.score('unknown'), [0, 0, 0])

    def test_independent_weighted_rank_fusion_and_lexical_gate(self):
        index = SimpleNamespace(documents=[{'id': 'A'}, {'id': 'B'}, {'id': 'C'}],
                                baseline=SimpleNamespace(score=lambda q: [3.0, 2.0, 0.0]),
                                aware=SimpleNamespace(score=lambda q: [3.0, 2.0, 0.0]),
                                gram_idf={'cat': 1.0}, vectors=[{'dog': 1}, {'cat': 1}, {'cat': 1}], norms=[1, 1, 1])
        scores = score_channels(index, 'cat')
        self.assertEqual(scores['character_trigram_tfidf'], [0, 1, 1])
        self.assertEqual(scores['fused_hybrid'], [.7 / 21, .7 / 22 + .3 / 21, 0])

    def test_independent_multigram_cosine_and_oov_norm(self):
        index = SimpleNamespace(documents=[{'id': 'A'}, {'id': 'B'}],
                                baseline=SimpleNamespace(score=lambda q: [0, 0]),
                                aware=SimpleNamespace(score=lambda q: [0, 0]), gram_idf={' ca': 1.0, 'cat': 2.0},
                                vectors=[{' ca': 3, 'cat': 4}, {'dog': 7}], norms=[5, 7])
        for query in ['cat', 'cat zzzzz']:
            scores = score_channels(index, query)['character_trigram_tfidf']
            self.assertAlmostEqual(scores[0], 11 / (5 * math.sqrt(5)), places=12)
            self.assertEqual(scores[1], 0)

    def test_settings_contract_catches_formula_mutation_without_rank_change(self):
        index = EvidenceIndex()
        original = BM25.score
        def scaled(model, query):
            return [score * 1.1 for score in original(model, query)]
        with patch.object(BM25, 'score', scaled):
            contract = scoring_contract(index, [{'id': 'query', 'question': 'cedar'}])
        self.assertFalse(contract['bm25_reference'])

    def test_settings_contract_catches_production_fusion_score_drift(self):
        index = EvidenceIndex()
        original = index.retrieve
        def drift(*args, **kwargs):
            rows = original(*args, **kwargs)
            return [{**row, 'score': row['score'] + .01} for row in rows]
        with patch.object(index, 'retrieve', side_effect=drift):
            contract = scoring_contract(index, [{'id': 'query', 'question': 'lost device'}])
        self.assertFalse(contract['production_channel_parity'])

    def test_all_four_channels_are_permutation_invariant(self):
        original = EvidenceIndex()
        corpus = json.loads((ROOT / 'data' / 'corpus.json').read_bytes())
        random.Random(308).shuffle(corpus['documents'])
        cases = json.loads((ROOT / 'data' / 'evaluation.json').read_bytes())['cases']
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'corpus.json'
            path.write_text(json.dumps(corpus))
            shuffled = EvidenceIndex(path)
            for case in cases:
                expected = score_channels(original, case['question'])
                actual = score_channels(shuffled, case['question'])
                for method in expected:
                    self.assertEqual({d['id']: v for d, v in zip(original.documents, expected[method], strict=True)},
                                     {d['id']: v for d, v in zip(shuffled.documents, actual[method], strict=True)})


class ExperimentReceiptReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = run_experiments()
        cls.baseline = json.loads(GATES.read_bytes())

    def test_baseline_rejects_nan_bool_bounds_and_malformed_containers(self):
        for field, value in [('total', True), ('total', -1), ('min_recall_at_3_passed', math.nan),
                             ('min_recall_at_1_passed', 37), ('min_mrr_at_3', math.nan), ('min_mrr_at_3', 1.1)]:
            baseline = copy.deepcopy(self.baseline)
            baseline['ablation']['raw_bm25']['all'][field] = value
            with self.subTest(field=field, value=value):
                self.assertFalse(check_regression(self.report, baseline)['passed'])
        for field in ['ablation', 'engine']:
            for value in [None, [], {}]:
                baseline = copy.deepcopy(self.baseline)
                baseline[field] = value
                self.assertFalse(check_regression(self.report, baseline)['passed'])
        report = copy.deepcopy(self.report)
        report['schema_version'] = True
        self.assertFalse(check_regression(report, self.baseline)['passed'])

    def test_cached_headlines_intervals_and_slices_must_match_cases(self):
        mutations = [lambda r: r['ablation'][0]['metrics']['recall_at_3'].update(passed=999),
                     lambda r: r['ablation'][0]['metrics']['recall_at_3'].update(wilson_95=[1, 1]),
                     lambda r: r['ablation'][0]['by_language']['ar'].update(mrr_at_3=1),
                     lambda r: r['failure_analysis'][0]['authored']['overall'].update(failure_ids=[]),
                     lambda r: r['document_clusters'].update(corpus_documents=1)]
        for mutate in mutations:
            report = copy.deepcopy(self.report)
            mutate(report)
            self.assertFalse(check_regression(report, self.baseline)['passed'])

    def test_complete_ranking_verifies_expected_source_beyond_top_three(self):
        row = {'ranked_ids': ['A', 'B', 'C', 'D'], 'ranked_scores': [4, 3, 2, 1],
               'top_3_ids': ['A', 'B', 'C'], 'top_3_scores': [4, 3, 2], 'positive_candidates': 4, 'expected_rank': 4}
        _assert_ablation_row(row, {'expected_ids': ['D']}, set('ABCD'))
        for mutation in [{'expected_rank': None}, {'expected_rank': 3}, {'positive_candidates': 3},
                         {'ranked_ids': ['A', 'B', 'C', 'A']}, {'ranked_scores': [4, 3, 2, math.nan]}]:
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                _assert_ablation_row({**row, **mutation}, {'expected_ids': ['D']}, set('ABCD'))

    def test_language_views_do_not_index_the_paired_translation(self):
        index = EvidenceIndex()
        arabic = single_language_index(index, 'ar')
        self.assertEqual(arabic.indexed_texts, [f"{d['title_ar']} {d['text_ar']}" for d in index.documents])
        changed = SimpleNamespace(documents=copy.deepcopy(index.documents))
        for doc in changed.documents:
            doc['title'] = 'unrelated English counterpart'
            doc['text_en'] = 'unrelated English counterpart'
        self.assertEqual(arabic.projection_sha256, single_language_index(changed, 'ar').projection_sha256)
        for control in self.report['language_controls']:
            opposite = 'en' if control['source_language'] == 'ar' else 'ar'
            for method in control['results']:
                self.assertEqual(method['by_language'][opposite]['recall_at_3']['passed'], 0)

    def test_controls_preserve_queries_and_validate_projection_identity(self):
        expected = self.report['identities']['supported_ids']
        for control in self.report['language_controls']:
            for method in control['results']:
                self.assertEqual([row['id'] for row in method['cases']], expected)
        report = copy.deepcopy(self.report)
        report['language_controls'][0]['projection_sha256'] = 'wrong'
        self.assertFalse(check_regression(report, self.baseline)['passed'])

    def test_document_weighting_does_not_treat_repeated_questions_as_new_documents(self):
        cases = [{'id': f'a{i}', 'expected_ids': ['A'], 'expected_rank': 1} for i in range(9)]
        cases += [{'id': 'b', 'expected_ids': ['B'], 'expected_rank': None}, {'id': 'multi', 'expected_ids': ['A', 'B'], 'expected_rank': 1}]
        result = document_clusters([{'method': 'test', 'cases': cases}], ['A', 'B', 'C'])['methods'][0]
        self.assertEqual(result['document_weighted_recall_at_3'], .5)
        self.assertEqual(result['by_document']['A']['cases'], 9)
        self.assertEqual(result['covered_documents'], 2)
        self.assertEqual(result['unrepresented_document_ids'], ['C'])
        self.assertEqual(result['excluded_multiple_expected_ids'], ['multi'])

    def test_cross_process_hash_seed_reproducibility(self):
        code = "import hashlib,json; from sanad.experiments import run_experiments; r=run_experiments(); r.pop('created_at'); print(hashlib.sha256(json.dumps(r,sort_keys=True,ensure_ascii=False).encode()).hexdigest())"
        digests = []
        for seed in ['1', '2', '3']:
            result = subprocess.run([sys.executable, '-c', code], cwd=ROOT, env={**os.environ, 'PYTHONHASHSEED': seed},
                                    text=True, capture_output=True, timeout=30, check=True)
            digests.append(result.stdout.strip())
        self.assertEqual(len(set(digests)), 1)

    def test_interrupted_atomic_replace_preserves_previous_report(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'report.json'
            original = b'{"previous": true}\n'
            path.write_bytes(original)
            with patch.object(Path, 'replace', side_effect=OSError('simulated replacement failure')), self.assertRaises(OSError):
                save_report(self.report, path)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(list(Path(folder).iterdir()), [path])

    def test_two_runs_have_identical_observations_excluding_timestamp(self):
        first = copy.deepcopy(self.report)
        second = run_experiments()
        first.pop('created_at')
        second.pop('created_at')
        self.assertEqual(hashlib.sha256(json.dumps(first, sort_keys=True).encode()).digest(),
                         hashlib.sha256(json.dumps(second, sort_keys=True).encode()).digest())


if __name__ == '__main__':
    unittest.main()
