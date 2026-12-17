"""Raw-wire regressions: independent of high-level HTTP client header normalization."""
import errno
import json
import select
import socket
import threading
import time
import unittest
from unittest.mock import patch

from sanad.server import REQUEST_TIMES, Handler, LocalServer
from sanad.validation import strict_json_loads


class ProtocolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = LocalServer(('127.0.0.1',0),Handler)
        cls.port = cls.server.server_port
        cls.thread = threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)

    def setUp(self):
        REQUEST_TIMES.clear()

    def raw(self,path='/api/query',headers=(),body=b'{"question":"device"}',method='POST',half_close=True):
        sock=socket.create_connection(('127.0.0.1',self.port),timeout=2)
        lines=[f'{method} {path} HTTP/1.1',f'Host: 127.0.0.1:{self.port}']
        if method=='POST':
            lines+=['Content-Type: application/json',f'Content-Length: {len(body)}']
        lines.extend(headers)
        sock.sendall(('\r\n'.join(lines)+'\r\n\r\n').encode()+body)
        if half_close:
            sock.shutdown(socket.SHUT_WR)
        reply=b''
        while True:
            part=sock.recv(65536)
            if not part:
                break
            reply+=part
        sock.close()
        return int(reply.split(b' ',2)[1]),reply

    def test_duplicate_authority_rejected(self):
        for host in [f'127.0.0.1:{self.port}','attacker.example']:
            self.assertEqual(self.raw('/api/health',[f'Host: {host}'],b'','GET')[0],403)

    def test_absolute_and_fragment_targets_rejected(self):
        for path in ['http://attacker.example/api/health','http://[/api/health','/api/health#fragment','/api\\health']:
            self.assertEqual(self.raw(path,body=b'',method='GET')[0],400)

    def test_duplicate_origin_rejected(self):
        headers=[f'Origin: http://127.0.0.1:{self.port}','Origin: https://attacker.example']
        self.assertEqual(self.raw(headers=headers)[0],403)

    def test_ambiguous_framing_and_duplicate_types_rejected(self):
        for header in ['Content-Length: 21','Content-Length: 9000','Transfer-Encoding: chunked']:
            self.assertEqual(self.raw(headers=[header])[0],400)
        self.assertEqual(self.raw(headers=['Content-Type: text/plain'])[0],415)
        self.assertEqual(self.raw(headers=['Content-Encoding: gzip'])[0],415)

    def test_truncated_body_cannot_trigger_evaluation(self):
        with patch('sanad.server.evaluate') as evaluate:
            # Send only two bytes after promising a much longer valid JSON body.
            sock=socket.create_connection(('127.0.0.1',self.port),timeout=2)
            sock.sendall((f'POST /api/evaluate HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\nContent-Type: application/json\r\nContent-Length: 100\r\n\r\n{{}}').encode())
            sock.shutdown(socket.SHUT_WR)
            reply=sock.recv(4096)
            sock.close()
            self.assertIn(b'400 Bad Request',reply)
            evaluate.assert_not_called()

    def test_ambiguous_or_nonfinite_json_rejected(self):
        for raw in [b'{"question":"secret","question":"device"}',b'{"question":"device","extra":NaN}',b'{"question":"device","extra":1e999}',b'\xff', '{"question":"device"}'.encode('utf-16')]:
            self.assertEqual(self.raw(body=raw)[0],400)

    def assert_trickle_cutoff(self, prefix, expected_status):
        deadline, limit = 0.12, 0.6
        with patch('sanad.server.REQUEST_READ_TIMEOUT', deadline):
            started = time.monotonic()
            with socket.create_connection(('127.0.0.1', self.port), timeout=limit) as sock:
                sock.sendall(prefix)
                sent = 0
                # Keep making progress until the peer responds or closes. Waiting
                # between writes avoids racing the 120 ms timer with a fourth byte.
                while not select.select([sock], [], [], 0.05)[0]:
                    self.assertLess(time.monotonic() - started, limit)
                    sock.sendall(b' ')
                    sent += 1
                self.assertGreater(sent, 0, 'Peer rejected the request before trickling began')
                self.assertGreaterEqual(time.monotonic() - started, deadline)
                # After the cutoff a peer may close without sending its error page.
                try:
                    reply = sock.recv(4096)
                except ConnectionResetError as exc:
                    self.assertEqual(exc.errno, errno.ECONNRESET)
                    reply = b''
                self.assertLess(time.monotonic() - started, limit)
                if reply:
                    self.assertRegex(reply, rb'^HTTP/1\.[01] ' + expected_status + rb' ')

    def test_header_trickle_has_absolute_deadline_and_no_action(self):
        with patch('sanad.server.ENGINE.query') as query:
            prefix = (f'POST /api/query HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n'
                      'Content-Type: application/json\r\nContent-Length: 0\r\nX-Trickle: ')
            self.assert_trickle_cutoff(prefix.encode(), b'408')
            query.assert_not_called()

    def test_body_trickle_has_absolute_deadline_and_no_action(self):
        with patch('sanad.server.evaluate') as evaluate:
            # Even with trailing spaces this is valid JSON, but the promised body is incomplete.
            prefix = (f'POST /api/evaluate HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n'
                      'Content-Type: application/json\r\nContent-Length: 100\r\n\r\n{}')
            self.assert_trickle_cutoff(prefix.encode(), b'400')
            evaluate.assert_not_called()

    def test_source_collection_carries_snapshot_identity(self):
        code,reply=self.raw('/api/documents',body=b'',method='GET')
        self.assertEqual(code,200)
        data=json.loads(reply.split(b'\r\n\r\n',1)[1])
        self.assertRegex(data['corpus_fingerprint'],r'^[0-9a-f]{64}$')


class StrictJSONTests(unittest.TestCase):
    def test_standard_unicode_and_finite_values(self):
        for raw in ['{"ar":"مرحبا","emoji":"😀","value":1.25}','{"emoji":"\\ud83d\\ude00"}']:
            self.assertEqual(strict_json_loads(raw),json.loads(raw))
            self.assertEqual(strict_json_loads(raw.encode()),json.loads(raw))

    def test_invalid_unicode_and_deep_values(self):
        for raw in ['{"x":"\\ud800"}','{"\\udfff":0}','['*66+'0'+']'*66]:
            with self.assertRaises(ValueError):
                strict_json_loads(raw)

    def test_duplicate_keys_rejected_at_any_depth(self):
        for raw in ['{"a":1,"a":2}','{"a":{"b":1,"b":2}}']:
            with self.assertRaises(ValueError):
                strict_json_loads(raw)


if __name__=='__main__':
    unittest.main()
