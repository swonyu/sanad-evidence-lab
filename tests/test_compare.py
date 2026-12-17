import unittest
from unittest.mock import patch

from sanad.engine import EvidenceEngine
from sanad.retrieval import tokenize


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

    def test_invalid_compare_input(self):
        for question in ['', None, 'x'*1001]:
            with self.assertRaises(ValueError):
                self.engine.compare(question)


if __name__ == '__main__':
    unittest.main()
