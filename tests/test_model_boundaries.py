import json
import os
import unittest
from unittest.mock import patch

from sanad.engine import EvidenceEngine, model_status, select_quote
from sanad.retrieval import EvidenceIndex


class ModelBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = EvidenceIndex().documents[0]

    @patch('sanad.engine.local_json')
    def test_discovery_wrong_shapes_are_unavailable(self, local):
        for value in [[], None, {'models':None}, {'models':42}, {'models':[None, {}, {'name':3}]}]:
            with self.subTest(value=value):
                local.return_value = value
                self.assertFalse(model_status()['available'])

    @patch.dict(os.environ, {'SANAD_OLLAMA_MODEL':'explicit-missing'})
    @patch('sanad.engine.local_json', return_value={'models':[{'name':'other-installed'}]})
    def test_explicit_model_never_silently_substituted(self, local):
        status = model_status()
        self.assertFalse(status['available'])
        self.assertIsNone(status['model'])
        self.assertIn('explicitly', status['reason'])

    @patch('sanad.engine.local_json')
    def test_response_shapes_are_rejected(self, local):
        for value in [[], None, {'response':None}, {'response':3}, {'response':'[]'}, {'response':'null'}, {'response':'42'}, {'response':'{"supported":"false"}'}]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                local.return_value = value
                select_quote('device', [self.doc], 'test')

    @patch('sanad.engine.local_json', return_value={'response':'{"supported":false}'})
    def test_model_can_abstain(self, local):
        self.assertIsNone(select_quote('unknown detail', [self.doc], 'test'))

    @patch('sanad.engine.select_quote', return_value=None)
    @patch('sanad.engine.model_status', return_value={'available':True, 'model':'test'})
    def test_model_abstention_is_visible(self, *_mocks):
        result = EvidenceEngine().query('device', generate=True)
        self.assertEqual(result['status'], 'abstained')
        self.assertEqual(result['support_assessment'], 'model_abstained')
        self.assertTrue(result['generation']['used'])
        self.assertEqual(result['citations'], [])

    def test_default_does_not_claim_verified_answer(self):
        result = EvidenceEngine().query('device')
        self.assertEqual(result['status'], 'evidence_found')
        self.assertEqual(result['support_assessment'], 'not_assessed')

    @patch('sanad.engine.local_json')
    def test_wrong_language_quote_rejected(self, local):
        local.return_value = {'response':json.dumps({'supported':True, 'document_id':self.doc['id'], 'quote':self.doc['text_ar']})}
        with self.assertRaises(ValueError):
            select_quote('lost device', [self.doc], 'test')

    @patch('sanad.engine.select_quote', side_effect=RecursionError())
    @patch('sanad.engine.model_status', return_value={'available':True, 'model':'test'})
    def test_pathological_model_json_falls_back(self, *_mocks):
        result = EvidenceEngine().query('device', generate=True)
        self.assertEqual(result['answer_kind'], 'extractive')
        self.assertIsNotNone(result['generation']['error'])

    @patch('sanad.engine.local_json')
    def test_quote_validation_still_applies_to_supported(self, local):
        local.return_value = {'response':json.dumps({'supported':True, 'document_id':self.doc['id'], 'quote':'Fabricated details unsupported by the source.'})}
        with self.assertRaises(ValueError):
            select_quote('device', [self.doc], 'test')


if __name__ == '__main__':
    unittest.main()
