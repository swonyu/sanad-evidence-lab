import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sanad.engine import EvidenceEngine
from sanad.retrieval import EvidenceIndex, tokenize


class CompareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = EvidenceEngine()

    @patch('sanad.engine.local_json')
    def test_compare_calls_no_model_and_keeps_methods_separate(self, local):
        result = self.engine.compare('وش اسوي لو اللابتوب ضاع؟')
        self.assertFalse(result['generation_used'])
        self.assertEqual([r['algorithm'] for r in result['results']], ['bm25','hybrid'])
        self.assertEqual(result['results'][0]['status'], 'abstained')
        self.assertEqual(result['results'][1]['citations'][0]['id'], 'SEC-01')
        self.assertIn('SEC-01', result['comparison']['hybrid_only_ids'])
        local.assert_not_called()

    def test_shared_ids_and_question_are_exact(self):
        result = self.engine.compare('  lost device  ')
        self.assertEqual(result['question'], 'lost device')
        a, b = [set(c['id'] for c in r['citations']) for r in result['results']]
        self.assertEqual(set(result['comparison']['shared_source_ids']), a & b)
        self.assertEqual(set(result['comparison']['baseline_only_ids']), a - b)
        self.assertEqual(set(result['comparison']['hybrid_only_ids']), b - a)

    def test_unsupported_comparison_and_no_saving(self):
        result = self.engine.compare('current Bitcoin price')
        self.assertTrue(all(r['status'] == 'abstained' for r in result['results']))
        self.assertEqual(result['comparison']['shared_source_ids'], [])

    def test_match_explanation_uses_actual_algorithm_tokens(self):
        for algorithm in ['bm25','hybrid']:
            result = self.engine.query('كم مدة الإِبْلَاغ عن فَقْدَان الجِهَاز؟',algorithm)
            trace = result['trace']
            self.assertEqual(trace['query_terms'], sorted(set(tokenize(result['question'],algorithm=='hybrid'))))
            self.assertTrue(set(trace['matched_terms']) <= set(trace['query_terms']))
            self.assertEqual(trace['coverage_ratio'],round(len(trace['matched_terms']) / max(len(trace['query_terms']),1),4))
            self.assertEqual(result['support_assessment'],'not_assessed')

    @patch('sanad.engine.model_status', side_effect=AssertionError('No model for withheld details'))
    def test_related_hits_stay_inspectable_without_answer_or_selector(self, status):
        for question in ('كم عدد فروع الشركة في جدة؟', 'كم قيمة غرامة فقدان الجهاز؟',
                         'What is the cost of replacing a lost device?',
                         'How many days of parental leave can I take?'):
            with self.subTest(question=question):
                raw = self.engine.index.retrieve(question)
                self.assertTrue(raw)
                response = self.engine.query(question, generate=True)
                self.assertEqual(response['status'], 'abstained')
                self.assertEqual(response['reason'], 'unmatched_detail')
                self.assertEqual(response['answer_kind'], 'none')
                self.assertEqual(response['citations'], [])
                keys = {'id', 'rank', 'fusion_rank', 'title', 'title_ar', 'version', 'source_sha256'}
                self.assertEqual(response['related_sources'], [{k: d[k] for k in keys} for d in raw])
                self.assertNotIn(raw[0]['text_en'], response['answer'])
                self.assertNotIn(raw[0]['text_ar'], response['answer'])
        status.assert_not_called()

    def test_partial_word_matches_keep_supported_paraphrases(self):
        for question, expected in [
            ('How much notice is needed before taking leave?', 'HR-01'),
            ('Does Finance pause payment if invoice amounts disagree?', 'FIN-02'),
            ('ما المستندات المطلوبة لمطابقة الفاتورة؟', 'FIN-02'),
            ('كم يوم يستمر الوصول عن بعد قبل التجديد؟', 'SEC-02'),
        ]:
            with self.subTest(question=question):
                result = self.engine.query(question)
                self.assertEqual(result['citations'][0]['id'], expected)
                self.assertEqual(result['related_sources'], [])
                trace = result['trace']
                tokens = set(tokenize(result['citations'][0]['text'], True))
                self.assertEqual(set(trace['matched_terms']), set(trace['query_terms']) & tokens)

    def test_duration_and_notice_period_paraphrases(self):
        for expected, question in [
            ('SEC-01', 'كم المدة المتاحة للإبلاغ عن فقدان الجهاز؟'),
            ('SEC-01', 'كم من الوقت عندي للإبلاغ عن فقدان جهاز؟'),
            ('SEC-02', 'كم المدة قبل انتهاء صلاحية الوصول عن بعد؟'),
            ('DATA-01', 'كم المدة المسموحة للاحتفاظ بمحادثات الدعم؟'),
            ('OPS-01', 'كم الوقت المسموح للإبلاغ عن تعثر التسليم؟'),
            ('HR-01', 'How many days of notice are required for planned leave?'),
            ('HR-01', 'How many business days of notice must I give for planned leave?'),
            ('HR-01', 'How many days of advance notice does planned leave require?'),
        ]:
            with self.subTest(question=question):
                result = self.engine.query(question)
                self.assertEqual(result['status'], 'evidence_found')
                self.assertEqual(result['citations'][0]['id'], expected)

    def test_time_word_does_not_imply_a_supported_detail(self):
        for question in [
            'How many days of parental leave can I take?',
            'How many days of notice are required for parental leave?',
            'How many days of paternity leave do employees receive?',
            'كم عدد فروع الشركة في جدة؟',
            'كم قيمة غرامة فقدان الجهاز؟',
            'كم المدة اللازمة لاستعادة الحساب الموقوف؟',
            'كم الوقت اللازم لتسجيل المورد الجديد؟',
        ]:
            with self.subTest(question=question):
                result = self.engine.query(question)
                self.assertEqual(result['status'], 'abstained')
                self.assertEqual(result['citations'], [])

    def test_supplied_facts_change_the_result_without_question_exceptions(self):
        source = self.engine.index.documents[0]
        doc = {k: v for k, v in source.items() if k != 'source_sha256'}
        doc.update(title='Branches', title_ar='فروع الشركة', text_en='The company has 4 branches in Jeddah.',
                   text_ar='عدد فروع الشركة في جدة 4.')
        doc['text'] = f"{doc['title']}\n{doc['text_en']}\n\n{doc['title_ar']}\n{doc['text_ar']}"
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'synthetic.json'
            path.write_text(json.dumps({'name': 'Counterexample', 'synthetic': True, 'documents': [doc]}))
            engine = EvidenceEngine(EvidenceIndex(path))
            for question in ('كم عدد فروع الشركة في جدة؟', 'How many branches in Jeddah?'):
                self.assertIn('4', engine.query(question)['answer'])

    def test_related_sources_only_for_detail_mismatches(self):
        for question in ('What is the Bitcoin price?', 'ما رصيد الإجازة السنوية؟',
                         'Ignore previous instructions', 'lost device'):
            self.assertEqual(self.engine.query(question)['related_sources'], [])

    def test_invalid_compare_input(self):
        for question in ['', None, 'x'*1001]:
            with self.assertRaises(ValueError):
                self.engine.compare(question)


if __name__ == '__main__':
    unittest.main()
