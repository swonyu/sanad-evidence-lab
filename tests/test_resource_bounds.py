import http.client
import threading
import unittest
from unittest.mock import patch

from sanad.server import EVALUATION_LOCK, GENERATION_LOCK, REQUEST_TIMES, Handler, LocalServer


class ResourceBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.server = LocalServer(('127.0.0.1', 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        REQUEST_TIMES.clear()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)

    def post(self, path, body):
        connection = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
        connection.request('POST', path, body=body, headers={'Content-Type':'application/json'})
        response = connection.getresponse()
        status = response.status
        response.read()
        connection.close()
        return status

    def test_concurrent_evaluation_rejected(self):
        EVALUATION_LOCK.acquire()
        try:
            self.assertEqual(self.post('/api/evaluate', '{}'), 409)
        finally:
            EVALUATION_LOCK.release()

    def test_concurrent_generation_rejected(self):
        GENERATION_LOCK.acquire()
        try:
            self.assertEqual(self.post('/api/query', '{"question":"device","generate":true}'), 429)
        finally:
            GENERATION_LOCK.release()

    def test_invalid_generation_releases_lock(self):
        self.assertEqual(self.post('/api/query', '{"generate":true}'), 422)
        self.assertTrue(GENERATION_LOCK.acquire(blocking=False))
        GENERATION_LOCK.release()

    def test_worker_limit_rejects_and_recovers(self):
        acquired = [self.server.worker_slots.acquire(blocking=False) for _ in range(self.server.max_workers)]
        self.assertTrue(all(acquired))
        connection = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
        connection.request('GET', '/api/health')
        response = connection.getresponse()
        self.assertEqual(response.status, 503)
        response.read()
        connection.close()
        for _ in acquired:
            self.server.worker_slots.release()
        self.assertEqual(self.post('/api/query', '{"question":"device"}'), 200)

    @patch('sanad.evaluate.implementation_fingerprint', return_value='changed-after-startup')
    def test_stale_running_code_cannot_write_fresh_report(self, _fingerprint):
        from sanad.evaluate import REPORT
        previous = REPORT.read_bytes() if REPORT.exists() else None
        self.assertEqual(self.post('/api/evaluate', '{}'), 409)
        self.assertEqual(REPORT.read_bytes() if REPORT.exists() else None, previous)

    @patch('sanad.server.evaluate', side_effect=OSError('simulated unwritable report'))
    def test_evaluation_failure_releases_lock(self, evaluate):
        # API is expected to return a controlled error rather than drop a connection.
        self.assertEqual(self.post('/api/evaluate', '{}'), 503)
        self.assertTrue(EVALUATION_LOCK.acquire(blocking=False))
        EVALUATION_LOCK.release()


if __name__ == '__main__':
    unittest.main()
