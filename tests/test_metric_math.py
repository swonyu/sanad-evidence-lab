import hashlib
import json
import types
import unittest

from sanad.evaluate import evaluate
from sanad.retrieval import ROOT


class ScriptedEngine:
    """Independent tiny oracle for evaluator math, not a retrieval implementation."""
    def __init__(self):
        cases = json.loads((ROOT/'data'/'evaluation.json').read_text())['cases']
        self.responses = {}
        self.index = types.SimpleNamespace(fingerprint=hashlib.sha256((ROOT/'data'/'corpus.json').read_bytes()).hexdigest())
        document_ids = [d['id'] for d in json.loads((ROOT/'data'/'corpus.json').read_text())['documents']]
        positive, negative = 0, 0
        for case in cases:
            if not case['should_abstain']:
                rank = positive % 4 + 1
                positive += 1
                citations = ([{'id':d} for d in document_ids if d not in case['expected_ids']][:rank-1] + [{'id':case['expected_ids'][0]}]) if rank <= 3 else []
                status = 'evidence_found' if citations else 'abstained'
            else:
                negative += 1
                status = 'abstained' if negative <= 6 else 'evidence_found'
                citations = [] if status == 'abstained' else [{'id':document_ids[0]}]
            self.responses[case['question']] = {'status':status,'citations':citations,'support_assessment':'not_assessed','trace':{'latency_ms':4.0}}

    def query(self, question, **kwargs):
        return self.responses.get(question, {'status':'abstained','citations':[],'support_assessment':'not_assessed','trace':{'latency_ms':4.0}})


class MetricMathTests(unittest.TestCase):
    def test_reference_metrics_from_scripted_outcomes(self):
        report = evaluate(ScriptedEngine(), save=False)
        for method in report['results']:
            metrics = method['metrics']
            self.assertEqual(metrics['recall_at_3'], .75)
            self.assertEqual(metrics['mrr_at_3'], .4583)
            self.assertEqual(metrics['answerable_coverage'], .75)
            self.assertEqual(metrics['abstention_accuracy'], .5)
            self.assertEqual(metrics['passed'], 33)
            self.assertEqual(metrics['total'], 48)
            self.assertEqual(metrics['p50_ms'], 4.0)
            self.assertEqual(metrics['p95_ms'], 4.0)


if __name__ == '__main__':
    unittest.main()
