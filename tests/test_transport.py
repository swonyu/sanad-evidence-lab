import http.client
import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from sanad.engine import EvidenceEngine, local_json, model_status


class MockModelHandler(BaseHTTPRequestHandler):
    mode = 'ok'
    calls = 0

    def log_message(self, *args):
        pass

    def do_GET(self):
        type(self).calls += 1
        if self.mode == 'redirect':
            self.send_response(302)
            self.send_header('Location', f'http://127.0.0.1:{self.server.server_port}/forbidden')
            self.end_headers()
            return
        body = json.dumps({'models': [{'name':'test'}]}).encode()
        self.send_response(200)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        if self.mode == 'trickle':
            try:
                for byte in body:
                    self.wfile.write(bytes([byte]))
                    self.wfile.flush()
                    time.sleep(.025)
            except (BrokenPipeError, ConnectionResetError):
                pass
        else:
            self.wfile.write(body)


class TransportTests(unittest.TestCase):
    def setUp(self):
        MockModelHandler.mode = 'ok'
        MockModelHandler.calls = 0
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), MockModelHandler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = patch('sanad.engine.OLLAMA_PORT', self.server.server_port)
        self.port.start()

    def tearDown(self):
        self.port.stop()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def test_real_local_transport(self):
        self.assertEqual(local_json('/api/tags')['models'][0]['name'], 'test')

    def test_redirect_not_followed(self):
        MockModelHandler.mode = 'redirect'
        with self.assertRaises(ValueError):
            local_json('/api/tags')
        self.assertEqual(MockModelHandler.calls, 1)

    def test_trickle_respects_absolute_deadline(self):
        MockModelHandler.mode = 'trickle'
        start = time.monotonic()
        with self.assertRaises((OSError, ValueError, http.client.HTTPException)):
            local_json('/api/tags', timeout=.12)
        self.assertLess(time.monotonic() - start, .4)

    def test_deadline_close_cannot_reconnect(self):
        original = http.client.HTTPConnection.request
        def delayed_request(connection, *args, **kwargs):
            time.sleep(.12)
            return original(connection, *args, **kwargs)
        start = time.monotonic()
        with patch.object(http.client.HTTPConnection, 'request', delayed_request), self.assertRaises((OSError, ValueError, http.client.HTTPException)):
            local_json('/api/tags', timeout=.08)
        self.assertEqual(MockModelHandler.calls, 0)
        self.assertLess(time.monotonic() - start, .4)

    @patch('sanad.engine.local_json', side_effect=http.client.BadStatusLine('invalid status'))
    def test_bad_status_discovery_unavailable(self, _local):
        self.assertFalse(model_status()['available'])

    @patch('sanad.engine.select_quote', side_effect=http.client.IncompleteRead(b'partial'))
    @patch('sanad.engine.model_status', return_value={'available':True, 'model':'test'})
    def test_incomplete_generation_fallback(self, *_mocks):
        result = EvidenceEngine().query('device', generate=True)
        self.assertEqual(result['answer_kind'], 'extractive')
        self.assertTrue(result['generation']['attempted'])
        self.assertFalse(result['generation']['used'])


if __name__ == '__main__':
    unittest.main()
