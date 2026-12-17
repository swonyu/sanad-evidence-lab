import copy
import io
import json
import math
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from sanad.experiments import (
    EXPERIMENT_IMPLEMENTATION_FINGERPRINT,
    GATES,
    METHODS,
    ablate,
    check_regression,
    failure_slices,
    main,
    proportion,
    retrieval_summary,
    run_experiments,
    save_report,
    score_channels,
    wilson_interval,
)
from sanad.retrieval import ROOT, EvidenceIndex


class WilsonTests(unittest.TestCase):
    def test_independent_reference_values(self):
        # Standard two-sided 95% Wilson values, not computed by production helpers.
        examples = [(0, 10, 0.0, 0.2775327998628892),
                    (10, 10, 0.7224672001371107, 1.0),
                    (5, 10, 0.236593090512564, 0.7634069094874361),
                    (50, 100, 0.4038315303659957, 0.5961684696340044)]
        for passed, total, low, high in examples:
            with self.subTest(passed=passed, total=total):
                result = wilson_interval(passed, total)
                self.assertAlmostEqual(result[0], low, places=12)
                self.assertAlmostEqual(result[1], high, places=12)

    def test_endpoints_satisfy_independent_score_test_equation(self):
        # Invert the score test directly: n * (observed - endpoint)^2 = z^2*p*(1-p).
        for passed, total in [(1, 7), (13, 20), (34, 36)]:
            for endpoint in wilson_interval(passed, total):
                self.assertAlmostEqual(total * (passed / total - endpoint) ** 2,
                                       1.959963984540054 ** 2 * endpoint * (1 - endpoint), places=12)

    def test_empty_and_invalid_counts(self):
        self.assertIsNone(wilson_interval(0, 0))
        self.assertEqual(proportion(0, 0), {'passed': 0, 'failed': 0, 'total': 0, 'rate': None, 'wilson_95': None})
        for passed, total in [(-1, 4), (5, 4), (0, -1), (True, 1), (1, 2.0)]:
            with self.subTest(passed=passed, total=total), self.assertRaises(ValueError):
                wilson_interval(passed, total)

    def test_small_sample_never_becomes_false_certainty(self):
        self.assertLess(wilson_interval(36, 36)[0], .91)
        self.assertGreater(wilson_interval(0, 20)[1], .16)


class AblationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = EvidenceIndex()
        cls.cases = json.loads((ROOT / 'data' / 'evaluation.json').read_bytes())['cases']
        cls.results = ablate(cls.index, cls.cases)

    def test_same_supported_queries_in_all_four_methods(self):
        expected = [c['id'] for c in self.cases if not c['should_abstain']]
        self.assertEqual(len(expected), 36)
        self.assertEqual([r['method'] for r in self.results], list(METHODS))
        for method in self.results:
            self.assertEqual([r['id'] for r in method['cases']], expected)
            self.assertEqual(method['by_language']['ar']['recall_at_3']['total'], 19)
            self.assertEqual(method['by_language']['en']['recall_at_3']['total'], 17)

    def test_channels_match_real_retriever_before_guardrails(self):
        for case in self.cases:
            scores = score_channels(self.index, case['question'])
            for method, production in [('raw_bm25', 'bm25'), ('fused_hybrid', 'hybrid')]:
                order = sorted(range(len(self.index.documents)), key=lambda i: (-scores[method][i], self.index.documents[i]['id']))
                wanted = [self.index.documents[i]['id'] for i in order if scores[method][i] > 0][:5]
                actual = self.index.retrieve(case['question'], production, top_k=5)
                self.assertEqual(wanted, [r['id'] for r in actual], case['id'])
                for row in actual:
                    i = next(i for i, doc in enumerate(self.index.documents) if doc['id'] == row['id'])
                    self.assertAlmostEqual(row['score'], scores[method][i], places=5)

    def test_character_channel_is_independent_of_lexical_scores(self):
        question = 'stolen company device'
        original = score_channels(self.index, question)['character_trigram_tfidf']
        self.assertGreater(max(original), 0)
        with patch.object(self.index.baseline, 'score', return_value=[0] * 16), patch.object(self.index.aware, 'score', return_value=[0] * 16):
            scores = score_channels(self.index, question)
        self.assertEqual(scores['character_trigram_tfidf'], original)
        self.assertEqual(scores['fused_hybrid'], [0] * 16)
        self.assertEqual(scores['raw_bm25'], [0] * 16)

    def test_independent_character_cosine_example(self):
        # A one-dimensional query and orthogonal documents have cosines 1 and 0.
        index = SimpleNamespace(baseline=self.index.baseline, aware=self.index.aware, gram_idf={'cat': 2.0},
                                vectors=[{'cat': 4.0}, {'dog': 3.0}], norms=[4.0, 3.0],
                                documents=[{'id': 'A'}, {'id': 'B'}])
        with patch.object(index.baseline, 'score', return_value=[0, 0]), patch.object(index.aware, 'score', return_value=[0, 0]):
            self.assertEqual(score_channels(index, 'cat')['character_trigram_tfidf'], [1.0, 0.0])

    def test_zero_overlap_never_receives_artificial_rank(self):
        cases = [{'id': 'none', 'question': '漢字測試', 'language': 'en', 'should_abstain': False, 'expected_ids': ['SEC-01']}]
        for result in ablate(self.index, cases):
            self.assertIsNone(result['cases'][0]['expected_rank'])
            self.assertEqual(result['cases'][0]['top_3_ids'], [])
            self.assertEqual(result['metrics']['mrr_at_3'], 0)

    def test_metrics_use_cutoff_and_reciprocal_ranks(self):
        result = retrieval_summary([{'expected_rank': rank} for rank in [1, 2, 3, 4, None]])
        self.assertEqual(result['recall_at_1']['passed'], 1)
        self.assertEqual(result['recall_at_3']['passed'], 3)
        self.assertAlmostEqual(result['mrr_at_3'], (1 + .5 + 1 / 3) / 5, places=6)

    def test_category_language_denominators_and_failures(self):
        result = failure_slices([
            {'id': 'a', 'category': 'supported', 'language': 'ar', 'passed': True},
            {'id': 'b', 'category': 'supported', 'language': 'ar', 'passed': False},
            {'id': 'c', 'category': 'unsupported', 'language': 'en', 'passed': False},
        ])
        self.assertEqual(result['by_category_language']['supported/ar']['total'], 2)
        self.assertEqual(result['by_category_language']['supported/ar']['failure_ids'], ['b'])
        self.assertEqual(result['overall']['passed'], 1)
        self.assertEqual(result['by_language']['en']['total'], 1)


class RegressionGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch('sanad.engine.local_json', side_effect=AssertionError('Offline means no local-model calls')):
            cls.report = run_experiments()
        cls.baseline = json.loads(GATES.read_bytes())

    def test_declared_baseline_stays_visible_alongside_updated_engine(self):
        result = check_regression(self.report, self.baseline)
        self.assertTrue(result['passed'], result)
        self.assertEqual(len(result['current_unsupported_source_match_ids']['bm25']), 13)
        self.assertEqual(result['current_unsupported_source_match_ids']['hybrid'], [])
        self.assertEqual(result['baseline_known_limitations'], self.baseline['known_limitations'])
        self.assertEqual(self.report['failure_analysis'][1]['authored']['overall']['passed'], 48)
        self.assertEqual(self.report['failure_analysis'][1]['unsupported_probes']['overall']['total'], 20)
        self.assertEqual(len(self.report['failure_analysis'][1]['unscored_review_ids']), 12)
        self.assertIn('not independently sampled', self.report['interval_warning'])

    def test_changed_data_or_settings_fails(self):
        for key in ['corpus_sha256', 'evaluation_sha256', 'challenge_sha256']:
            report = copy.deepcopy(self.report)
            report['identities'][key] = 'changed'
            self.assertFalse(check_regression(report, self.baseline)['passed'])
        report = copy.deepcopy(self.report)
        report['settings']['fusion']['rank_constant'] = 60
        self.assertFalse(check_regression(report, self.baseline)['passed'])

    def test_new_implementation_hash_is_not_automatic_failure(self):
        report = copy.deepcopy(self.report)
        report['implementation_sha256'] = 'new-implementation'
        self.assertTrue(check_regression(report, self.baseline)['passed'])

    def test_degraded_rank_fails_even_if_cached_headline_still_passes(self):
        report = copy.deepcopy(self.report)
        report['ablation'][1]['cases'][0]['expected_rank'] = 4
        self.assertFalse(check_regression(report, self.baseline)['passed'])

    def test_missing_duplicate_and_unexpected_cases_fail(self):
        for mutation in ['missing', 'duplicate', 'unexpected']:
            report = copy.deepcopy(self.report)
            rows = report['failure_analysis'][0]['cases']
            if mutation == 'missing':
                rows.pop()
            elif mutation == 'duplicate':
                rows[-1] = copy.deepcopy(rows[0])
            else:
                rows[-1]['id'] = 'unexpected'
            self.assertFalse(check_regression(report, self.baseline)['passed'])

    def test_degraded_engine_results_fail_with_real_execution(self):
        # Mutate retrieval itself: do not merely edit a favorable summary metric.
        with patch.object(EvidenceIndex, 'retrieve', return_value=[]):
            degraded = run_experiments()
        result = check_regression(degraded, self.baseline)
        self.assertFalse(result['passed'])
        self.assertTrue(any('previously passing fixtures regressed' in failure for failure in result['failures']))

    def test_previously_passing_negative_cannot_trade_places_with_known_failure(self):
        report = copy.deepcopy(self.report)
        control, hybrid = report['failure_analysis']
        rows = {row['id']: row for row in hybrid['probe_cases']}
        # Both are English personnel questions. Seed one known BM25 error in
        # a copy, then move the error to a protected case without changing rates.
        error = next(row for row in control['probe_cases'] if row['id'] == 'U16')
        self.assertFalse(error['passed'])
        rows['U16'].update(error)
        hybrid['unsupported_probes'] = failure_slices(list(rows.values()))
        self.assertTrue(check_regression(report, self.baseline)['passed'])
        for key in ('status', 'passed', 'source_match', 'retrieved_ids'):
            rows['U11'][key], rows['U16'][key] = rows['U16'][key], rows['U11'][key]
        hybrid['unsupported_probes'] = failure_slices(list(rows.values()))
        result = check_regression(report, self.baseline)
        self.assertFalse(result['passed'])
        self.assertIn('hybrid/unsupported_probes: previously passing fixtures regressed: U11', result['failures'])

    def test_contradictory_outcomes_and_malformed_inputs_fail_closed(self):
        for malformed in [None, [], {}, {'schema_version': 1}]:
            self.assertFalse(check_regression(malformed, self.baseline)['passed'])
        report = copy.deepcopy(self.report)
        report['failure_analysis'][0]['cases'][0]['passed'] = False
        self.assertFalse(check_regression(report, self.baseline)['passed'])
        for bad_rank in [True, 0, -1, math.nan, '1', 17]:
            report = copy.deepcopy(self.report)
            report['ablation'][0]['cases'][0]['expected_rank'] = bad_rank
            self.assertFalse(check_regression(report, self.baseline)['passed'])

    def test_missing_methods_fail(self):
        for key in ['ablation', 'failure_analysis']:
            report = copy.deepcopy(self.report)
            report[key].pop()
            self.assertFalse(check_regression(report, self.baseline)['passed'])

    def test_report_write_and_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            path = Path(directory) / 'experiments.json'
            with patch('sanad.experiments.run_experiments', return_value=copy.deepcopy(self.report)):
                self.assertEqual(main(['--check', '--output', str(path)]), 0)
            self.assertTrue(json.loads(path.read_text())['regression_gate']['passed'])
            degraded = copy.deepcopy(self.report)
            degraded['ablation'][1]['cases'][0]['expected_rank'] = None
            with patch('sanad.experiments.run_experiments', return_value=degraded):
                self.assertEqual(main(['--check', '--output', str(path)]), 1)
                self.assertEqual(main(['--output', str(path)]), 0)
            with patch('sanad.experiments.run_experiments', side_effect=ValueError('malformed fixtures')):
                self.assertEqual(main(['--check', '--output', str(path)]), 2)

    def test_reviewer_contradictory_ablation_reproduction_fails(self):
        report = copy.deepcopy(self.report)
        report['ablation'][1]['cases'][0].update(expected_rank=1, top_3_ids=['NONEXISTENT'], top_3_scores=[-1], positive_candidates=0)
        self.assertFalse(check_regression(report, self.baseline)['passed'])

    def test_reviewer_crashed_negatives_reproduction_fails(self):
        report = copy.deepcopy(self.report)
        for result in report['failure_analysis']:
            for row in result['cases']:
                if row['should_abstain']:
                    row.update(status='CRASHED', passed=True)
            for row in result['probe_cases']:
                row.update(status='CRASHED', passed=True, source_match=False)
        self.assertFalse(check_regression(report, self.baseline)['passed'])

    def test_all_fixture_metadata_is_bound_to_canonical_records(self):
        mutations = {'question': 'different question', 'language': 'xx', 'category': 'different category',
                     'should_abstain': 'false', 'expected_ids': ['NONEXISTENT']}
        for group in ['ablation', 'authored', 'probes']:
            for field, value in mutations.items():
                with self.subTest(group=group, field=field):
                    report = copy.deepcopy(self.report)
                    row = report['ablation'][0]['cases'][0] if group == 'ablation' else report['failure_analysis'][0]['cases' if group == 'authored' else 'probe_cases'][0]
                    row[field] = value
                    self.assertFalse(check_regression(report, self.baseline)['passed'])
        report = copy.deepcopy(self.report)
        report['failure_analysis'][0]['probe_cases'][0]['expectation'] = 'pretend supported'
        self.assertFalse(check_regression(report, self.baseline)['passed'])

    def test_ablation_ids_scores_counts_and_ranks_are_cross_checked(self):
        row = self.report['ablation'][1]['cases'][0]
        mutations = [
            {'top_3_ids': ['NONEXISTENT', *row['top_3_ids'][1:]]},
            {'top_3_ids': [row['top_3_ids'][0]] * len(row['top_3_ids'])},
            {'top_3_scores': [-1, *row['top_3_scores'][1:]]},
            {'top_3_scores': [0, *row['top_3_scores'][1:]]},
            {'top_3_scores': [math.nan, *row['top_3_scores'][1:]]},
            {'top_3_scores': [math.inf, *row['top_3_scores'][1:]]},
            {'top_3_scores': [True, *row['top_3_scores'][1:]]},
            {'top_3_scores': []}, {'top_3_scores': list(reversed(row['top_3_scores']))},
            {'positive_candidates': 0}, {'positive_candidates': True}, {'positive_candidates': 17},
            {'expected_rank': None}, {'expected_rank': 2}, {'expected_rank': 4},
            {'top_3_ids': [], 'top_3_scores': [], 'positive_candidates': 0},
        ]
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                report = copy.deepcopy(self.report)
                report['ablation'][1]['cases'][0].update(mutation)
                self.assertFalse(check_regression(report, self.baseline)['passed'])

    def test_unknown_status_or_inconsistent_engine_citations_fail(self):
        for field in ['cases', 'probe_cases']:
            for mutation in [{'status': 'CRASHED'}, {'status': None}, {'retrieved_ids': ['NONEXISTENT']},
                             {'retrieved_ids': ['SEC-01', 'SEC-01']}, {'status': 'evidence_found', 'retrieved_ids': []},
                             {'status': 'abstained', 'retrieved_ids': ['SEC-01']}]:
                with self.subTest(field=field, mutation=mutation):
                    report = copy.deepcopy(self.report)
                    report['failure_analysis'][0][field][0].update(mutation)
                    self.assertFalse(check_regression(report, self.baseline)['passed'])
        report = copy.deepcopy(self.report)
        report['failure_analysis'][0]['probe_cases'][0]['source_match'] = 1
        self.assertFalse(check_regression(report, self.baseline)['passed'])

    def test_canonical_fixture_bytes_checked_not_only_report_claim(self):
        original = Path.read_bytes
        def changed(path):
            raw = original(path)
            return raw + b' ' if path == ROOT / 'data' / 'evaluation.json' else raw
        with patch.object(Path, 'read_bytes', changed):
            self.assertFalse(check_regression(self.report, self.baseline)['passed'])

    def test_experiment_source_drift_after_import_rejected_before_execution(self):
        original = Path.read_bytes
        for filename in ['experiments.py', 'report_validation.py']:
            def changed(path, filename=filename):
                raw = original(path)
                return raw + b'\n# source drift\n' if path == ROOT / 'sanad' / filename else raw
            with self.subTest(filename=filename), patch.object(Path, 'read_bytes', changed), patch('sanad.experiments.evaluate') as evaluate_mock:
                with self.assertRaisesRegex(ValueError, 'changed after import'):
                    run_experiments()
            evaluate_mock.assert_not_called()
        self.assertEqual(self.report['implementation_sha256'], EXPERIMENT_IMPLEMENTATION_FINGERPRINT)

    def test_experiment_source_drift_during_run_rejected_before_reporting(self):
        with patch('sanad.experiments.experiment_implementation_fingerprint', side_effect=[EXPERIMENT_IMPLEMENTATION_FINGERPRINT, 'changed']):
            with self.assertRaisesRegex(ValueError, 'changed after import'):
                run_experiments()

    def test_nonfinite_report_never_replaces_valid_output(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'experiments.json'
            path.write_text('{"old": true}\n')
            with self.assertRaises(ValueError):
                save_report({'bad': math.nan}, path)
            self.assertEqual(json.loads(path.read_text()), {'old': True})
            self.assertEqual(list(Path(directory).iterdir()), [path])


if __name__ == '__main__':
    unittest.main()
