import os
import unittest
from unittest.mock import patch

from sanad.engine import model_status


class LocalModelPolicyTests(unittest.TestCase):
    def candidate(self, **kwargs):
        return {'name':'local-test', 'size':100_000_000, 'details':{'format':'gguf'}, **kwargs}

    @patch.dict(os.environ, {'SANAD_OLLAMA_MODEL':''})
    @patch('sanad.engine.local_json')
    def test_cloud_names_and_remote_metadata_are_rejected(self, local):
        for candidate in [self.candidate(name='qwen:cloud'), self.candidate(remote_host='https://example.com'), self.candidate(remote_model='qwen-remote'), self.candidate(size=100), self.candidate(details={})]:
            with self.subTest(candidate=candidate):
                local.return_value = {'models':[candidate]}
                self.assertFalse(model_status()['available'])
                self.assertFalse(any(call.args[0] == '/api/generate' for call in local.call_args_list))

    @patch.dict(os.environ, {'SANAD_OLLAMA_MODEL':''})
    @patch('sanad.engine.local_json')
    def test_show_remote_metadata_is_rejected(self, local):
        local.side_effect = [{'models':[self.candidate()]}, {'remote_host':'https://example.com', 'details':{'format':'gguf'}}]
        self.assertFalse(model_status()['available'])

    @patch.dict(os.environ, {'SANAD_OLLAMA_MODEL':''})
    @patch('sanad.engine.local_json')
    def test_local_weight_metadata_is_accepted(self, local):
        local.side_effect = [{'models':[self.candidate()]}, {'details':{'format':'gguf'}}]
        status = model_status()
        self.assertTrue(status['available'])
        self.assertTrue(status['local_weights_checked'])
        self.assertEqual(status['model'], 'local-test')

    @patch.dict(os.environ, {'SANAD_OLLAMA_MODEL':'qwen:cloud'})
    @patch('sanad.engine.local_json')
    def test_explicit_cloud_selection_never_substituted(self, local):
        local.return_value = {'models':[self.candidate(name='qwen:cloud'), self.candidate()]}
        status = model_status()
        self.assertFalse(status['available'])
        self.assertIsNone(status['model'])
        self.assertIn('remote/cloud', status['reason'])


if __name__ == '__main__':
    unittest.main()
