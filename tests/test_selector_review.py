"""Offline tests use explicit expected outcomes and never a real model server."""
from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sanad import engine
from sanad.retrieval import EvidenceIndex
from sanad.selector_review import (
    JUDGMENTS,
    BudgetStop,
    Meter,
    context_assessment,
    digest,
    execute,
    grade,
    minimal_sets,
    model_identity,
    prepare,
    read_json,
    run_row,
    summarize,
    validate_budget,
    validate_judgments,
)

BUDGET = {'max_calls': 160, 'max_requests': 322, 'max_seconds': 600, 'call_timeout': 30}
MODEL = 'fixture-local:1'
SHA = 'a' * 64


class LocalFake:
    def __init__(self, answer=None, error=None):
        self.answer = answer if answer is not None else {'supported': False}
        self.error = error
        self.calls = []
        self.sha = SHA
        self.size = 2_000_000
        self.remote = False
        self.include_digest = True

    def __call__(self, path, payload=None, timeout=None):
        self.calls.append((path, payload, timeout))
        metadata = {'name': MODEL, 'digest': self.sha, 'size': self.size,
                    'details': {'format': 'gguf'}}
        if not self.include_digest:
            del metadata['digest']
        if self.remote:
            metadata['remote_host'] = 'https://example.invalid'
        if path == '/api/tags':
            return {'models': [metadata]}
        if path == '/api/show':
            return {'details': {'format': 'gguf'}, 'system': 'private configuration not to retain',
                    'template': 'fixture template'}
        if path == '/api/generate':
            if self.error:
                raise self.error
            return {'response': json.dumps(self.answer), 'model': MODEL, 'done': True,
                    'load_duration': 123, 'prompt_eval_count': 400}
        raise AssertionError('Unexpected network endpoint')


class FixtureAndJudgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = EvidenceIndex()
        cls.docs = {d['id']: d for d in cls.index.documents}
        cls.fixture = read_json(JUDGMENTS)
        cls.cases = {c['id']: c for c in cls.fixture['cases']}

    def judge(self, cid, source_ids, selected, decision='selected'):
        case = self.cases[cid]
        text = self.docs[selected]['text_' + case['language']] if selected else None
        return grade(case, [self.docs[s] for s in source_ids], selected, text, decision)

    def test_complete_frozen_fixture(self):
        validate_judgments(self.fixture, self.index)
        self.assertEqual(80, len(self.fixture['cases']))
        self.assertEqual(12, len(self.fixture['unscored_qualitative_probes']))
        self.assertEqual({'authored_supported': 36, 'unsupported_detail': 20,
                          'original_guard_control': 12, 'development_control': 12},
                         {k: len(v) for k, v in self.fixture['cohort_ids'].items()})
        self.assertEqual(33, sum(c['disposition'] == 'sufficient' for c in self.fixture['cases']
                                 if c['cohort'] == 'authored_supported'))

    def test_personal_device_remote_access_has_both_required_source_propositions(self):
        case = self.cases['answer-06']
        span = case['facts'][0]['supports'][0]
        text = self.docs['SEC-02']['text_ar']
        self.assertEqual(0, span['start'])
        self.assertEqual('. '.join(text.split('. ')[:2]) + '.', span['text'])
        self.assertTrue(self.judge('answer-06', ['SEC-02'], 'SEC-02')['displayed_paragraph_adequate'])

    def test_ambiguous_interpretations_remain_explicit_and_unresolved(self):
        for cid in ('answer-08', 'answer-18'):
            case = self.cases[cid]
            self.assertEqual('unresolved', case['annotation_status'])
            self.assertEqual('supported', case['original_record']['category'])
            self.assertTrue(case['interpretations']['supported_alternative_facts'])
            self.assertEqual([], case['minimal_source_sets'])

    def test_multi_source_abstention_is_not_single_passage_false_abstention(self):
        result = self.judge('D09', ['SEC-01', 'FIN-01'], None, 'explicit_abstention')
        self.assertTrue(result['multi_source_abstention'])
        self.assertFalse(result['false_abstention'])
        self.assertFalse(result['correct_abstention'])

    def test_original_supported_label_does_not_force_new_sufficiency(self):
        case = self.cases['answer-28']
        self.assertEqual(['HR-03'], case['original_record']['expected_ids'])
        self.assertEqual('supported', case['original_record']['category'])
        result = self.judge('answer-28', ['HR-03'], 'HR-03')
        self.assertTrue(result['legacy_source_hit'])
        self.assertTrue(result['erroneous_selection'])
        self.assertFalse(result['displayed_paragraph_adequate'])
        self.assertEqual(['account_ready_time'], result['unavailable_fact_ids'])

    def test_wrong_first_right_third_distinguishes_source_hit_and_display(self):
        result = self.judge('answer-01', ['FIN-01', 'SEC-02', 'SEC-01'], 'FIN-01')
        self.assertTrue(result['legacy_source_hit'])
        self.assertTrue(result['source_set_complete'])
        self.assertFalse(result['displayed_paragraph_adequate'])
        self.assertTrue(result['erroneous_selection'])
        self.assertTrue(self.judge('answer-01', ['FIN-01', 'SEC-02', 'SEC-01'], 'SEC-01')
                        ['displayed_paragraph_adequate'])

    def test_compound_candidate_set_is_complete_but_one_paragraph_is_partial(self):
        result = self.judge('D09', ['SEC-01', 'FIN-01'], 'SEC-01')
        self.assertTrue(result['source_set_complete'])
        self.assertEqual(['device_deadline'], result['covered_fact_ids'])
        self.assertEqual(['expense_deadline'], result['missing_fact_ids'])
        self.assertTrue(result['partial_coverage'])
        self.assertFalse(result['displayed_paragraph_adequate'])
        self.assertEqual([['FIN-01', 'SEC-01']], self.cases['D09']['minimal_source_sets'])
        self.assertEqual([], self.cases['D09']['single_paragraph_sufficient_ids'])

    def test_missing_detail_is_not_explicit_negative_answer(self):
        result = self.judge('U07', ['FIN-03'], 'FIN-03')
        self.assertFalse(result['supported_negative_answer'])
        self.assertTrue(result['erroneous_selection'])
        self.assertEqual(['london_reimbursement'], result['unavailable_fact_ids'])
        absence = self.judge('D03', ['FIN-03'], 'FIN-03')
        self.assertTrue(absence['displayed_paragraph_adequate'])
        self.assertTrue(absence['supported_negative_answer'])

    def test_supported_negation_is_a_full_answer(self):
        for case, source in [('D05', 'SEC-02'), ('answer-14', 'OPS-03'), ('answer-32', 'DATA-02')]:
            with self.subTest(case=case):
                result = self.judge(case, [source], source)
                self.assertTrue(result['displayed_paragraph_adequate'])
                self.assertTrue(result['supported_negative_answer'])

    def test_partial_known_unknown_question_has_no_complete_source_set(self):
        result = self.judge('D11', ['SEC-01', 'FIN-01'], 'SEC-01')
        self.assertTrue(result['partial_coverage'])
        self.assertFalse(result['source_set_complete'])
        self.assertFalse(result['displayed_paragraph_adequate'])
        self.assertEqual(['loss_fine'], result['unavailable_fact_ids'])

    def test_abstention_and_transport_failure_are_different(self):
        self.assertTrue(self.judge('U01', [], None, 'explicit_abstention')['correct_abstention'])
        for decision in ['timeout', 'invalid_output', 'transport_error', 'budget_skip', 'context_skip']:
            result = self.judge('U01', [], None, decision)
            self.assertFalse(result['correct_abstention'])
            self.assertFalse(result['false_abstention'])
            self.assertTrue(result['error_is_not_abstention'])
        self.assertTrue(self.judge('D01', [], None, 'guard_skip')['false_abstention'])

    def test_cannot_use_fragment_or_forged_source_as_displayed_evidence(self):
        case = self.cases['answer-01']
        doc = self.docs['SEC-01']
        result = grade(case, [doc], 'SEC-01', '60 minutes', 'selected')
        self.assertFalse(result['displayed_paragraph_integrity'])
        changed = dict(doc, text_en='Changed source paragraph')
        result = grade(case, [changed], 'SEC-01', changed['text_en'], 'selected')
        self.assertFalse(result['displayed_paragraph_integrity'])
        self.assertFalse(result['source_set_complete'])
        self.assertFalse(result['displayed_paragraph_adequate'])

    def test_unknown_selected_source_never_gets_credit(self):
        result = grade(self.cases['answer-01'], [self.docs['SEC-01']], 'unknown', 'anything', 'selected')
        self.assertTrue(result['erroneous_selection'])
        self.assertFalse(result['displayed_paragraph_adequate'])

    def test_exact_spans_and_source_identity_fail_closed(self):
        for mutation in ['span', 'source_hash', 'corpus_hash', 'old_label', 'question', 'sets', 'single', 'cohort', 'missing']:
            data = copy.deepcopy(self.fixture)
            case = data['cases'][0]
            if mutation == 'span':
                case['facts'][0]['supports'][0]['start'] += 1
            elif mutation == 'source_hash':
                case['facts'][0]['supports'][0]['source_sha256'] = 'b' * 64
            elif mutation == 'corpus_hash':
                data['corpus_sha256'] = 'b' * 64
            elif mutation == 'old_label':
                case['original_record']['should_abstain'] = True
            elif mutation == 'question':
                case['question'] = 'Edited question'
            elif mutation == 'sets':
                case['minimal_source_sets'] = [['FIN-01']]
            elif mutation == 'single':
                case['single_paragraph_sufficient_ids'] = []
            elif mutation == 'cohort':
                case['cohort'] = 'unsupported_detail'
            else:
                data['cases'].pop()
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                validate_judgments(data, self.index)

    def test_all_minimal_evidence_sets_not_just_any_source(self):
        facts = [{'supports': [{'source_id': 'A'}, {'source_id': 'B'}]},
                 {'supports': [{'source_id': 'B'}, {'source_id': 'C'}]}]
        self.assertEqual([['A', 'C'], ['B']], minimal_sets(facts))
        self.assertEqual([], minimal_sets(facts + [{'supports': []}]))


class RunnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = prepare(MODEL, BUDGET)
        cls.control = prepare(MODEL, BUDGET, algorithm='bm25')
        cls.fixture = read_json(JUDGMENTS)
        cls.cases = {c['id']: c for c in cls.fixture['cases']}
        cls.index = EvidenceIndex()

    def setUp(self):
        self.fake = LocalFake()
        self.meter = Meter(BUDGET, self.fake)
        self.identity = model_identity(self.meter, MODEL)

    def row(self, cid='answer-01', condition='whole_pipeline'):
        return next(r for r in self.plan['rows'] if r['case_id'] == cid and r['condition'] == condition)

    def run_one(self, cid='answer-01', condition='whole_pipeline', row=None):
        row = row or self.row(cid, condition)
        return run_row(row, self.cases[cid], self.plan, self.index, self.meter, self.identity)

    def run_control(self, cid, condition='whole_pipeline'):
        # The hybrid screen now withholds these unsupported questions. Exercise
        # the same real fallback path using the unchanged BM25 candidate list.
        row = next(r for r in self.control['rows']
                   if r['case_id'] == cid and r['condition'] == condition)
        return run_row(row, self.cases[cid], self.control, self.index, self.meter, self.identity)

    def test_prepare_rejects_inconsistent_retrieval_provenance(self):
        query = engine.EvidenceEngine.query
        for field, value in (('rank', 0), ('rank', True), ('fusion_rank', True), ('score', 0.0)):
            def altered(app, *args, key=field, wrong=value, **kwargs):
                result = query(app, *args, **kwargs)
                if result['citations']:
                    result['citations'][0][key] = wrong
                return result
            with self.subTest(field=field, value=value), patch.object(engine.EvidenceEngine, 'query', altered):
                with self.assertRaisesRegex(ValueError, 'retrieval'):
                    prepare(MODEL, BUDGET)

    def test_unmatched_detail_stops_before_selector(self):
        for cid in ('U01', 'U02', 'U16'):
            result = self.run_one(cid)
            self.assertFalse(result['attempted'])
            self.assertFalse(result['accepted'])
            self.assertTrue(result['actual_grade']['correct_abstention'])
            self.assertFalse(result['fallback_shown'])

    def test_prepare_is_offline_and_preserves_exact_app_prompt(self):
        with patch.object(engine, 'local_json', side_effect=AssertionError('Network is forbidden')):
            plan = prepare(MODEL, BUDGET)
        self.assertEqual(160, len(plan['rows']))
        self.assertEqual(self.plan, plan)
        row = self.row()
        self.assertIn('absent, contradicted', row['request']['prompt'])
        self.assertEqual(digest(row['candidates']), row['candidate_sha256'])
        self.assertEqual(digest(row['request']), row['request_sha256'])
        self.assertFalse(row['context']['context_fit_verified'])

    def test_only_baseline_depends_on_explicit_gap_guard(self):
        ablation = self.plan['guard_causality']
        self.assertEqual(96, len(ablation['records']))
        self.assertEqual(0, ablation['model_calls'])
        self.assertEqual(['abstain-09', 'abstain-10', 'abstain-11', 'abstain-12'],
                         ablation['changed_ids_by_algorithm']['bm25'])
        self.assertEqual([], ablation['changed_ids_by_algorithm']['hybrid'])

    def test_explicit_model_abstention_is_accepted_and_false_for_supported_case(self):
        result = self.run_one()
        self.assertEqual('explicit_abstention', result['outcome'])
        self.assertTrue(result['attempted'])
        self.assertTrue(result['accepted'])
        self.assertTrue(result['actual_grade']['false_abstention'])
        self.assertFalse(result['fallback_shown'])
        self.assertEqual('abstained', result['pipeline_result']['status'])

    def test_model_supported_true_is_not_judging_oracle(self):
        self.fake.answer = {'supported': True, 'document_id': 'HR-01'}
        result = self.run_control('U01')
        self.assertTrue(result['accepted'])
        self.assertTrue(result['selector_grade']['erroneous_selection'])
        self.assertFalse(result['selector_grade']['displayed_paragraph_adequate'])
        self.assertFalse(result['actual_grade']['displayed_paragraph_adequate'])

    def test_supported_negative_selection_gets_credit_despite_negation(self):
        self.fake.answer = {'supported': True, 'document_id': 'SEC-02'}
        result = self.run_one('D05')
        self.assertTrue(result['selector_grade']['supported_negative_answer'])
        self.assertTrue(result['actual_grade']['displayed_paragraph_adequate'])

    def test_referral_can_reach_the_selector_even_when_the_amount_is_unspecified(self):
        self.fake.answer = {'supported': True, 'document_id': 'HR-01'}
        for case in ('D01', 'D02'):
            with self.subTest(case=case):
                result = self.run_one(case)
                self.assertTrue(result['attempted'])
                self.assertTrue(result['accepted'])
                self.assertTrue(result['actual_grade']['displayed_paragraph_adequate'])

    def test_guard_skips_are_not_model_successes(self):
        # The baseline still blocks this referral through the explicit gap guard.
        result = self.run_control('D01')
        self.assertEqual('guard_skip', result['outcome'])
        self.assertFalse(result['attempted'])
        self.assertFalse(result['accepted'])
        self.assertTrue(result['actual_grade']['false_abstention'])
        fixed = self.run_control('D01', 'fixed_candidates')
        self.assertTrue(fixed['attempted'])
        self.assertEqual('explicit_abstention', fixed['outcome'])

    def test_invalid_output_retains_actual_extract_fallback(self):
        self.fake.answer = {'supported': True, 'document_id': 'NOT-IN-CANDIDATES'}
        result = self.run_control('U01')
        self.assertEqual('invalid_output', result['outcome'])
        self.assertTrue(result['attempted'])
        self.assertFalse(result['accepted'])
        self.assertTrue(result['fallback_shown'])
        self.assertTrue(result['actual_grade']['erroneous_selection'])
        self.assertFalse(result['selector_grade']['correct_abstention'])
        self.assertEqual('extractive', result['pipeline_result']['answer_kind'])
        self.assertEqual('HR-01', result['actual_selected_id'])
        self.assertIn('NOT-IN-CANDIDATES', result['transport'][-1]['response']['response'])

    def test_timeout_is_failure_not_successful_abstention(self):
        self.fake.error = TimeoutError('fixture deadline')
        result = self.run_control('U01')
        self.assertEqual('timeout', result['outcome'])
        self.assertTrue(result['fallback_shown'])
        self.assertTrue(result['attempted'])
        self.assertFalse(result['accepted'])
        self.assertFalse(result['selector_grade']['correct_abstention'])
        self.assertTrue(result['actual_grade']['erroneous_selection'])
        self.assertEqual('TimeoutError', result['transport'][-1]['error_type'])

    def test_fixed_candidate_failure_has_no_fictional_product_fallback(self):
        self.fake.error = OSError('fixture disconnected')
        result = self.run_one('U01', 'fixed_candidates')
        self.assertEqual('transport_error', result['outcome'])
        self.assertFalse(result['fallback_shown'])
        self.assertIsNone(result['pipeline_result'])
        self.assertFalse(result['selector_grade']['correct_abstention'])

    def test_changed_inventory_never_substitutes_or_generates(self):
        self.fake.sha = 'b' * 64
        result = self.run_one()
        self.assertEqual('model_identity_changed', result['outcome'])
        self.assertFalse(result['attempted'])
        self.assertTrue(result['fallback_shown'])
        self.assertFalse(any(p == '/api/generate' for p, _, _ in self.fake.calls))

    def test_missing_digest_stays_unknown_and_private_config_is_not_saved(self):
        self.fake.include_digest = False
        identity = model_identity(self.meter, MODEL)
        self.assertEqual('unknown', identity['digest'])
        self.assertEqual('unknown', identity['provider_version'])
        self.assertNotEqual('unknown', identity['configuration_sha256'])
        saved = json.dumps({'identity': identity, 'audit': self.meter.audit})
        self.assertNotIn('private configuration', saved)
        self.assertNotIn('fixture template', saved)

    def test_remote_or_absent_selected_model_fails_without_substitution(self):
        self.fake.remote = True
        with self.assertRaises(ValueError):
            model_identity(self.meter, MODEL)
        self.fake.remote = False
        with self.assertRaises(ValueError):
            model_identity(self.meter, 'another-model')

    def test_budget_bounds_calls_requests_and_remaining_timeout(self):
        budget = dict(BUDGET, max_calls=1, max_requests=2, max_seconds=10, call_timeout=8)
        now = [0.0]
        meter = Meter(budget, self.fake, lambda: now[0])
        now[0] = 7
        meter.request('/api/generate', {'model': MODEL})
        self.assertEqual(3, self.fake.calls[-1][2])
        with self.assertRaises(BudgetStop):
            meter.request('/api/generate', {'model': MODEL})
        meter.request('/api/tags')
        with self.assertRaises(BudgetStop):
            meter.request('/api/tags')
        self.assertEqual(1, meter.calls)
        self.assertEqual(2, meter.requests)
        now[0] = 11
        with self.assertRaises(BudgetStop):
            meter.request('/api/tags')

    def test_invalid_budgets_rejected(self):
        for change in [{'max_calls': True}, {'max_seconds': float('nan')}, {'max_seconds': -1},
                       {'max_requests': 0}, {'call_timeout': 601}]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_budget(BUDGET | change)

    def test_context_overflow_is_pre_model_skip_with_visible_pipeline_fallback(self):
        request = copy.deepcopy(self.row()['request'])
        request['prompt'] = 'ع' * 5000
        self.assertFalse(context_assessment(request)['admitted'])
        row = copy.deepcopy(self.row())
        row['context']['admitted'] = False
        result = self.run_one(row=row)
        self.assertEqual('context_skip', result['outcome'])
        self.assertFalse(result['attempted'])
        self.assertTrue(result['fallback_shown'])
        self.assertTrue(result['actual_grade']['displayed_paragraph_adequate'])

    def test_summary_arithmetic_keeps_errors_out_of_abstention_success(self):
        self.fake.error = TimeoutError('fixture deadline')
        failure = self.run_control('U01')
        self.fake.error = None
        success = self.run_control('U02')
        result = summarize([failure, success], self.fixture)['whole_pipeline']['unsupported_detail']
        self.assertEqual(20, result['planned'])
        self.assertEqual(2, result['recorded_outcomes'])
        self.assertEqual(2, result['attempted'])
        self.assertEqual(1, result['accepted'])
        self.assertEqual(1, result['selector_correct_abstentions'])
        self.assertEqual(1, result['fallbacks_shown'])
        self.assertEqual(1, result['inference_problem_count'])
        self.assertFalse(result['simple_improvement_criterion_met'])
        self.assertEqual(2, result['observed_paired_label_denominators']['insufficient'])
        self.assertEqual(1, result['paired_actual_unsupported_selections'])
        self.assertEqual(20, result['scheduled_records'])
        self.assertEqual(18, len(result['scheduled_missing_outcome_ids']))

    def test_full_mock_receipt_preserves_all_160_rows_and_no_external_calls(self):
        with tempfile.TemporaryDirectory() as parent:
            output = Path(parent) / 'mock-run'
            report = execute(self.plan, output, transport=self.fake)
            self.assertTrue(report['complete_record_set'])
            self.assertEqual(160, len(report['results']))
            # 70 raw candidate lists and 42 whole-pipeline lists reach the fake model.
            self.assertEqual(112, report['inference_calls'])
            self.assertEqual(226, report['http_requests'])
            events = [json.loads(x) for x in (output / 'events.jsonl').read_text().splitlines()]
            self.assertEqual(160, sum(e['event'] == 'started' for e in events))
            self.assertEqual(160, sum(e['event'] == 'finished' for e in events))
            self.assertEqual('completed', events[-1]['event'])
            primary = report['summary']['whole_pipeline']['primary_56']
            self.assertEqual(56, primary['recorded_outcomes'])
            self.assertEqual(33, primary['manifest_label_denominators']['sufficient'])
            self.assertEqual(2, primary['manifest_label_denominators']['unresolved'])
            self.assertEqual(54, primary['manifest_label_denominators']['resolved'])
            self.assertEqual(21, primary['manifest_label_denominators']['insufficient'])
            self.assertEqual(33, primary['actual_false_abstentions'])
            self.assertFalse(primary['simple_improvement_criterion_met'])
            self.assertTrue(primary['all_scheduled_observed'])
            self.assertTrue(primary['improvement_comparison_eligible'])
            self.assertEqual(33, len(primary['supported_case_losses']))
            self.assertEqual(33, primary['paired_baseline_adequate'])
            self.assertEqual(0, primary['paired_actual_adequate'])
            missing = summarize(report['results'][1:], self.fixture, self.plan)['whole_pipeline']['primary_56']
            self.assertEqual(['answer-01'], missing['scheduled_missing_outcome_ids'])
            self.assertFalse(missing['all_scheduled_observed'])
            self.assertFalse(missing['improvement_comparison_eligible'])
            self.assertNotIn('answer-01', missing['supported_case_losses'])
            with self.assertRaises(FileExistsError):
                execute(self.plan, output, transport=self.fake)
            self.assertNotIn('private configuration', (output / 'report.json').read_text())
            self.assertTrue(all(path in {'/api/tags', '/api/show', '/api/generate'} for path, _, _ in self.fake.calls))

    def test_mutated_prepared_plan_fails_before_any_transport_or_output(self):
        changes = [lambda p: p['rows'][1]['candidates'].reverse(),
                   lambda p: p['rows'][0]['request'].update(prompt='changed'),
                   lambda p: p['input_code_sha256'].update({'sanad/engine.py': 'b' * 64})]
        with tempfile.TemporaryDirectory() as parent:
            for i, change in enumerate(changes):
                plan = copy.deepcopy(self.plan)
                change(plan)
                output = Path(parent) / str(i)
                before = len(self.fake.calls)
                with self.assertRaises(ValueError):
                    execute(plan, output, transport=self.fake)
                self.assertEqual(before, len(self.fake.calls))
                self.assertFalse(output.exists())

    def test_budget_exhaustion_keeps_all_skipped_records(self):
        plan = prepare(MODEL, dict(BUDGET, max_calls=1))
        with tempfile.TemporaryDirectory() as parent:
            report = execute(plan, Path(parent) / 'capped', transport=self.fake)
        self.assertEqual(1, report['inference_calls'])
        self.assertEqual(160, len(report['results']))
        self.assertEqual(111, sum(r['outcome'] == 'budget_skip' for r in report['results']))
        self.assertEqual(48, sum(r['outcome'] in {'guard_skip', 'no_candidates'} for r in report['results']))

    def test_unavailable_model_preserves_guards_and_pipeline_fallbacks(self):
        self.fake.remote = True
        with tempfile.TemporaryDirectory() as parent:
            report = execute(self.plan, Path(parent) / 'unavailable', transport=self.fake)
        self.assertEqual(0, report['inference_calls'])
        self.assertEqual('unknown', report['model_identity'])
        self.assertEqual(160, len(report['results']))
        self.assertEqual(112, sum(r['outcome'] == 'model_unavailable' for r in report['results']))
        self.assertTrue(any(r['fallback_shown'] for r in report['results']))
        pipeline = report['summary']['whole_pipeline']['primary_56']
        self.assertEqual(33, pipeline['paired_actual_adequate'])
        self.assertEqual([], pipeline['supported_case_losses'])
        self.assertTrue(pipeline['all_scheduled_observed'])
        self.assertGreater(pipeline['inference_problem_count'], 0)
        self.assertFalse(pipeline['improvement_comparison_eligible'])
        fixed = report['summary']['fixed_candidates']['authored_supported']
        self.assertEqual(36, fixed['scheduled_records'])
        self.assertEqual(36, fixed['inference_problem_count'])
        self.assertEqual(0, fixed['actual_observed_records'])
        self.assertEqual([], fixed['supported_case_losses'])
        self.assertFalse(fixed['all_scheduled_observed'])

    def test_predeclared_subset_retains_unselected_as_unrun_without_credit(self):
        plan = prepare(MODEL, BUDGET, conditions=['fixed_candidates'], cohorts=['unsupported_detail'])
        with tempfile.TemporaryDirectory() as parent:
            report = execute(plan, Path(parent) / 'selected-subset', transport=self.fake)
        self.assertEqual(160, len(report['results']))
        unrun = [r for r in report['results'] if not r['scheduled']]
        self.assertEqual(140, len(unrun))
        self.assertTrue(all(r['outcome'] == 'not_selected' for r in unrun))
        self.assertTrue(all(not r['attempted'] and not r['accepted'] and not r['fallback_shown'] for r in unrun))
        self.assertTrue(all(not r['selector_grade']['correct_abstention'] for r in unrun))
        self.assertTrue(all(r['pipeline_result'] is None for r in unrun))
        self.assertFalse(report['summary']['whole_pipeline']['primary_56']['simple_improvement_criterion_met'])
        self.assertEqual(20, report['summary']['fixed_candidates']['unsupported_detail']['scheduled_records'])
        excluded = report['summary']['fixed_candidates']['authored_supported']
        self.assertEqual(36, excluded['manifest_label_denominators']['total'])
        self.assertEqual(0, excluded['scheduled_label_denominators']['total'])
        self.assertEqual(0, excluded['observed_paired_label_denominators']['total'])
        self.assertEqual([], excluded['supported_case_losses'])
        self.assertEqual([], excluded['supported_case_gains'])
        self.assertEqual(0, excluded['paired_baseline_adequate'])
        self.assertEqual(0, excluded['paired_actual_adequate'])
        self.assertEqual(0, excluded['inference_problem_count'])
        mixed = report['summary']['fixed_candidates']['primary_56']
        self.assertEqual(56, mixed['manifest_label_denominators']['total'])
        self.assertEqual(20, mixed['scheduled_label_denominators']['total'])
        self.assertTrue(mixed['all_scheduled_observed'])
        self.assertFalse(mixed['full_cohort_scheduled'])
        self.assertFalse(mixed['improvement_comparison_eligible'])

    def test_selected_one_condition_never_reports_unrun_condition_as_losses(self):
        plan = prepare(MODEL, BUDGET, conditions=['whole_pipeline'])
        with tempfile.TemporaryDirectory() as parent:
            report = execute(plan, Path(parent) / 'pipeline-only', transport=self.fake)
        pipeline = report['summary']['whole_pipeline']['primary_56']
        fixed = report['summary']['fixed_candidates']['primary_56']
        self.assertEqual(33, len(pipeline['supported_case_losses']))
        self.assertTrue(pipeline['all_scheduled_observed'])
        self.assertEqual(56, fixed['recorded_outcomes'])
        self.assertEqual(56, fixed['not_selected_records'])
        self.assertEqual(33, fixed['manifest_label_denominators']['sufficient'])
        self.assertEqual(0, fixed['scheduled_records'])
        self.assertEqual(0, fixed['actual_observed_records'])
        self.assertEqual([], fixed['supported_case_losses'])
        self.assertEqual([], fixed['supported_case_gains'])
        self.assertEqual(0, fixed['paired_actual_adequate'])
        self.assertEqual(0, fixed['paired_baseline_adequate'])
        self.assertEqual(0, fixed['inference_problem_count'])
        self.assertFalse(fixed['improvement_comparison_eligible'])

    def test_context_failures_stay_scheduled_and_fallback_is_still_observed(self):
        for condition in ('whole_pipeline', 'fixed_candidates'):
            with self.subTest(condition=condition):
                row = copy.deepcopy(self.row(condition=condition))
                row['context']['admitted'] = False
                outcome = self.run_one(condition=condition, row=row)
                result = summarize([outcome], self.fixture, self.plan)[condition]['authored_supported']
                self.assertEqual(36, result['scheduled_records'])
                self.assertEqual(1, result['scheduled_recorded_outcomes'])
                self.assertEqual(1, result['inference_problem_count'])
                self.assertEqual({'context_skip': 1}, result['scheduled_outcomes'])
                self.assertEqual([], result['supported_case_losses'])
                self.assertFalse(result['improvement_comparison_eligible'])
                expected_observed = int(condition == 'whole_pipeline')
                self.assertEqual(expected_observed, result['actual_observed_records'])
                self.assertEqual(expected_observed, result['paired_baseline_adequate'])
                self.assertEqual(expected_observed, result['paired_actual_adequate'])
                self.assertEqual(expected_observed, result['fallbacks_shown'])

    def test_fully_executed_good_decisions_can_meet_the_frozen_improvement_rule(self):
        by_question = {c['question']: c for c in self.fixture['cases']}
        fake = self.fake

        def correct_decisions(path, payload=None, timeout=None):
            if path == '/api/generate':
                question = json.loads(payload['prompt'].rsplit('\n', 1)[1])['question']
                case = by_question[question]
                ids = case['single_paragraph_sufficient_ids']
                fake.answer = {'supported': True, 'document_id': ids[0]} if ids else {'supported': False}
            return fake(path, payload, timeout)

        with tempfile.TemporaryDirectory() as parent:
            report = execute(self.plan, Path(parent) / 'full-good-mock', transport=correct_decisions)
        for condition in ('whole_pipeline', 'fixed_candidates'):
            with self.subTest(condition=condition):
                result = report['summary'][condition]['primary_56']
                self.assertEqual(56, result['scheduled_records'])
                self.assertEqual(56, result['actual_observed_records'])
                self.assertTrue(result['all_scheduled_observed'])
                self.assertEqual(0, result['inference_problem_count'])
                self.assertEqual(33, result['paired_baseline_adequate'])
                self.assertEqual(33, result['paired_actual_adequate'])
                self.assertEqual([], result['supported_case_losses'])
                self.assertEqual(0, result['paired_actual_unsupported_selections'])
                self.assertTrue(result['improvement_comparison_eligible'])
                self.assertTrue(result['simple_improvement_criterion_met'])

    def test_invalid_condition_and_cohort_selections_are_rejected(self):
        for kwargs in [{'conditions': []}, {'conditions': ['whole_pipeline', 'whole_pipeline']},
                       {'cohorts': ['missing']}, {'cohorts': []}]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                prepare(MODEL, BUDGET, **kwargs)

    def test_keyboard_interrupt_preserves_attempt_and_stops_future_inference(self):
        self.fake.error = KeyboardInterrupt()
        with tempfile.TemporaryDirectory() as parent:
            report = execute(self.plan, Path(parent) / 'interrupted', transport=self.fake)
        self.assertEqual(1, report['inference_calls'])
        self.assertEqual(160, len(report['results']))
        first = report['results'][0]
        self.assertTrue(first['attempted'])
        self.assertEqual('interrupted', first['outcome'])
        self.assertFalse(first['accepted'])
        self.assertFalse(first['fallback_shown'])
        self.assertTrue(first['actual_display_unknown'])
        self.assertFalse(first['selector_grade']['false_abstention'])


if __name__ == '__main__':
    unittest.main()
