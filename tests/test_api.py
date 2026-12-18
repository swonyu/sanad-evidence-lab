import http.client
import json
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from sanad.server import REQUEST_TIMES, Handler, LocalServer


class APITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = LocalServer(('127.0.0.1', 0), Handler)
        cls.port = cls.server.server_port
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)

    def setUp(self):
        REQUEST_TIMES.clear()

    def request(self, method, path, payload=None, headers=None, raw=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        h = {'Content-Type': 'application/json'}
        h.update(headers or {})
        body = raw if raw is not None else json.dumps(payload or {})
        conn.request(method, path, body=body if method == 'POST' else None, headers=h)
        response = conn.getresponse()
        data, hdr = response.read(), dict(response.getheaders())
        conn.close()
        return response.status, data, hdr

    def test_health(self):
        code, data, headers = self.request('GET', '/api/health')
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(data)['status'], 'ok')
        self.assertIn("frame-ancestors 'none'", headers['Content-Security-Policy'])
        self.assertEqual(headers['Cache-Control'], 'no-store')
        self.assertNotIn('Access-Control-Allow-Origin', headers)

    def test_documents(self):
        code, data, _ = self.request('GET', '/api/documents')
        self.assertEqual(code, 200)
        self.assertEqual(len(json.loads(data)['documents']), 16)

    def test_query(self):
        code, data, _ = self.request('POST', '/api/query', {'question': 'كم مدة الإبلاغ عن فقدان الجهاز؟'})
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(data)['citations'][0]['id'], 'SEC-01')

    def test_compare_endpoint(self):
        code, body, _ = self.request('POST','/api/compare',{'question':'lost device'})
        self.assertEqual(code,200)
        self.assertEqual(len(json.loads(body)['results']),2)
        self.assertFalse(json.loads(body)['generation_used'])

    def test_compare_cannot_enable_generation(self):
        self.assertEqual(self.request('POST','/api/compare',{'question':'device','generate':True})[0],422)

    def test_citation_verification_endpoint(self):
        code, body, _ = self.request('GET','/api/documents/SEC-01')
        self.assertEqual(code,200)
        document = json.loads(body)['document']
        payload = {'source_id':document['id'],'version':document['version'],'source_sha256':document['source_sha256']}
        code, body, _ = self.request('POST','/api/verify-citation',payload)
        self.assertEqual(code,200)
        self.assertTrue(json.loads(body)['verified'])
        payload['source_sha256'] = '0'*64
        self.assertFalse(json.loads(self.request('POST','/api/verify-citation',payload)[1])['verified'])

    def test_unpaired_unicode_surrogate_is_controlled(self):
        self.assertEqual(self.request('POST','/api/query',{'question':'device\ud800'})[0],400)

    def test_bad_json(self):
        self.assertEqual(self.request('POST', '/api/query', raw='{broken')[0], 400)
        self.assertEqual(self.request('POST', '/api/query', raw='[]')[0], 400)

    def test_deep_json_rejected(self):
        self.assertEqual(self.request('POST', '/api/query', raw='[' * 1500 + '0' + ']' * 1500)[0], 400)

    def test_missing_question(self):
        self.assertEqual(self.request('POST', '/api/query', {})[0], 422)

    def test_invalid_generation_type(self):
        self.assertEqual(self.request('POST', '/api/query', {'question':'device', 'generate':'true'})[0], 422)

    def test_content_type(self):
        self.assertEqual(self.request('POST', '/api/query', headers={'Content-Type':'text/plain'})[0], 415)

    def test_origin_protection(self):
        self.assertEqual(self.request('POST', '/api/query', {'question':'device'}, {'Origin':'https://attacker.example'})[0], 403)

    def test_dns_rebinding_protection(self):
        self.assertEqual(self.request('GET', '/api/health', headers={'Host':'attacker.example'})[0], 403)

    def test_traversal_not_served(self):
        for path in ['/../data/corpus.json', '/%2e%2e/.env', '/artifacts/evaluation.json']:
            self.assertEqual(self.request('GET', path)[0], 404)

    def test_body_limit(self):
        self.assertEqual(self.request('POST', '/api/query', raw='x' * 8193)[0], 413)

    def test_saved_evaluation_opens_without_a_new_run(self):
        code, data, _ = self.request('GET', '/api/evaluation')
        self.assertEqual(code, 200)
        self.assertEqual(len(json.loads(data)['results']), 2)

    def test_evaluation(self):
        with TemporaryDirectory() as directory:
            report = Path(directory) / 'evaluation.json'
            with patch('sanad.evaluate.REPORT', report):
                code, data, _ = self.request('POST', '/api/evaluate')
            self.assertEqual(code, 200)
            self.assertEqual(len(json.loads(data)['results']), 2)
            self.assertEqual(json.loads(report.read_bytes()), json.loads(data))

    def test_rate_limit(self):
        import time
        REQUEST_TIMES['127.0.0.1'].extend([time.monotonic()] * 60)
        self.assertEqual(self.request('POST', '/api/query', {'question':'device'})[0], 429)


if __name__ == '__main__':
    unittest.main()
