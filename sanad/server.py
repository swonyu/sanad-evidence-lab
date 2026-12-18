"""Dependency-free loopback-only demo API. Not an internet production server."""
from __future__ import annotations

import argparse
import json
import mimetypes
import re
import socket
import threading
import time
from collections import defaultdict, deque
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from . import __version__
from .engine import EvidenceEngine, model_status
from .evaluate import REPORT, SourcesChangedError, evaluate, load_report
from .retrieval import ROOT
from .validation import strict_json_loads

ENGINE = EvidenceEngine()
EVALUATION_LOCK = threading.Lock()
GENERATION_LOCK = threading.BoundedSemaphore(1)
RATE_LOCK = threading.Lock()
REQUEST_TIMES: dict[str, deque] = defaultdict(deque)
REQUEST_READ_TIMEOUT = 5.0


@contextmanager
def read_deadline(connection, seconds):
    expired = threading.Event()

    def abort():
        expired.set()
        try:
            connection.shutdown(socket.SHUT_RD)
        except OSError:
            pass

    timer = threading.Timer(seconds, abort)
    timer.daemon = True
    timer.start()
    try:
        yield expired
        if expired.is_set():
            raise TimeoutError("Request read deadline exceeded")
    finally:
        timer.cancel()


ALGORITHMS = [
    {'id': 'bm25', 'label': 'BM25 baseline', 'description': 'Standard token-based lexical retrieval.'},
    {'id': 'hybrid', 'label': 'Arabic-aware hybrid', 'description': 'Arabic normalization and dialect rewrites, BM25 and character TF-IDF rank fusion, then a preference for complete policy titles. No semantic embeddings.'},
]


class Handler(BaseHTTPRequestHandler):
    server_version = f'Sanad/{__version__}'

    def handle_one_request(self):
        expired = threading.Event()
        self._header_expired = expired
        self._header_deadline = time.monotonic() + REQUEST_READ_TIMEOUT
        def abort_headers():
            expired.set()
            try:
                self.connection.shutdown(socket.SHUT_RD)
            except OSError:
                pass
        self._header_timer = threading.Timer(REQUEST_READ_TIMEOUT, abort_headers)
        self._header_timer.daemon = True
        self._header_timer.start()
        try:
            return super().handle_one_request()
        finally:
            self._header_timer.cancel()

    def parse_request(self):
        try:
            valid = super().parse_request()
            if valid and (self._header_expired.is_set() or time.monotonic() >= self._header_deadline):
                self.send_error(408, 'Request headers timed out')
                return False
            return valid
        finally:
            self._header_timer.cancel()

    def log_message(self, fmt, *args):
        # Never log request URLs, questions, source text, identifiers or model prompts.
        pass

    def respond(self, status: int, body: bytes = b'', content_type: str = 'application/json; charset=utf-8'):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def json(self, status: int, data: dict):
        self.respond(status, json.dumps(data, ensure_ascii=False, allow_nan=False).encode())

    def valid_host(self) -> bool:
        port = self.server.server_port
        hosts = self.headers.get_all('Host', [])
        return len(hosts) == 1 and hosts[0] in {f'127.0.0.1:{port}', f'localhost:{port}'}

    def request_path(self):
        if not self.path.startswith('/') or self.path.startswith('//') or '#' in self.path or '\\' in self.path:
            raise ValueError('Only origin-form request paths are supported')
        return urlparse(self.path).path

    def do_GET(self):
        if not self.valid_host():
            return self.json(403, {'error': 'Only loopback hosts are allowed'})
        try:
            path = self.request_path()
        except ValueError:
            return self.json(400, {'error': 'Invalid request path'})
        if path == '/api/status':
            return self.json(200, {'name': 'Sanad Evidence Lab', 'version': __version__, 'corpus': {'name': ENGINE.index.name, 'documents': len(ENGINE.index.documents), 'chunks': len(ENGINE.index.documents), 'fingerprint': ENGINE.index.fingerprint, 'synthetic': True}, 'generation': model_status(), 'algorithms': ALGORITHMS})
        if path == '/api/documents':
            return self.json(200, {'documents': ENGINE.index.documents, 'corpus_fingerprint': ENGINE.index.fingerprint})
        if path.startswith('/api/documents/'):
            source_id = path.removeprefix('/api/documents/')
            document = next((d for d in ENGINE.index.documents if d['id'] == source_id), None)
            return self.json(200, {'document': document, 'corpus_fingerprint': ENGINE.index.fingerprint}) if document else self.json(404, {'error': 'Unknown source document'})
        if path == '/api/evaluation':
            if not REPORT.exists():
                return self.json(404, {'error': 'No evaluation report yet. Run an evaluation.'})
            try:
                return self.json(200, load_report(ENGINE))
            except (OSError, ValueError, KeyError, TypeError, RecursionError):
                return self.json(409, {'error': 'The saved report is invalid or stale. Restart the server if sources changed, then run a fresh evaluation.'})
        if path == '/api/health':
            return self.json(200, {'status': 'ok', 'version': __version__})
        static = {'/': 'index.html', '/index.html': 'index.html', '/app.js': 'app.js', '/style.css': 'style.css'}
        if path in static:
            file = ROOT / 'sanad' / 'static' / static[path]
            if file.exists():
                content_type = (mimetypes.guess_type(file.name)[0] or 'text/plain') + '; charset=utf-8'
                return self.respond(200, file.read_bytes(), content_type)
        if path == '/favicon.ico':
            return self.respond(204)
        self.json(404, {'error': 'Not found'})

    def do_POST(self):
        if not self.valid_host():
            return self.json(403, {'error': 'Only loopback hosts are allowed'})
        origins = self.headers.get_all('Origin', [])
        if len(origins) > 1:
            return self.json(403, {'error': 'Ambiguous origin is not allowed'})
        origin = origins[0] if origins else None
        if origin and origin not in {f'http://127.0.0.1:{self.server.server_port}', f'http://localhost:{self.server.server_port}'}:
            return self.json(403, {'error': 'Cross-origin requests are not allowed'})
        types = self.headers.get_all('Content-Type', [])
        if len(types) != 1 or types[0].split(';')[0].strip().lower() != 'application/json':
            return self.json(415, {'error': 'Content-Type must be application/json'})
        lengths = self.headers.get_all('Content-Length', [])
        if len(lengths) > 1 or (lengths and not re.fullmatch(r'[0-9]+', lengths[0])):
            return self.json(400, {'error': 'Invalid or ambiguous content length'})
        length = int(lengths[0]) if lengths else 0
        if self.headers.get('Content-Encoding', 'identity').lower() != 'identity':
            return self.json(415, {'error': 'Compressed request bodies are not supported'})
        if not 0 <= length <= 8192:
            return self.json(413, {'error': 'Request body is too large'})
        if self.headers.get('Transfer-Encoding'):
            return self.json(400, {'error': 'Transfer encoding is not supported'})
        with RATE_LOCK:
            now = time.monotonic()
            recent = REQUEST_TIMES[self.client_address[0]]
            while recent and recent[0] < now - 60:
                recent.popleft()
            if len(recent) >= 60:
                return self.json(429, {'error': 'Demo request limit reached. Try again in one minute.'})
            recent.append(now)
        try:
            self.connection.settimeout(5)
            with read_deadline(self.connection, REQUEST_READ_TIMEOUT):
                raw = self.rfile.read(length)
                if len(raw) != length:
                    raise ValueError('Incomplete request body')
            payload = strict_json_loads(raw or b'{}')
            if not isinstance(payload, dict):
                raise ValueError('Body must be a JSON object')
        except (ValueError, OSError, RecursionError):
            return self.json(400, {'error': 'Invalid JSON object'})
        try:
            path = self.request_path()
        except ValueError:
            return self.json(400, {'error': 'Invalid request path'})
        if path == '/api/evaluate':
            if not EVALUATION_LOCK.acquire(blocking=False):
                return self.json(409, {'error': 'An evaluation is already running'})
            try:
                response_status, response_data = 200, evaluate(ENGINE)
            except SourcesChangedError:
                response_status, response_data = 409, {'error': 'Source files changed after server startup. Restart the server before evaluating.'}
            except (OSError, ValueError, KeyError):
                response_status, response_data = 503, {'error': 'Evaluation could not be saved. Check the project data and artifacts folder permissions.'}
            finally:
                EVALUATION_LOCK.release()
            return self.json(response_status, response_data)
        if path == '/api/verify-citation':
            try:
                return self.json(200, ENGINE.index.verify_citation(payload.get('source_id'), payload.get('version'), payload.get('source_sha256')))
            except (ValueError, TypeError):
                return self.json(422, {'error': 'Supply source_id, version and a 64-character hexadecimal source_sha256.'})
        if path == '/api/compare':
            if payload.get('generate', False) is not False:
                return self.json(422, {'error': 'Comparison is retrieval-only and does not call a model.'})
            try:
                return self.json(200, ENGINE.compare(payload.get('question'), payload.get('top_k', 3)))
            except (ValueError, TypeError):
                return self.json(422, {'error': 'Question must be 1–1000 characters and top_k must be an integer from 1 to 5.'})
        if path == '/api/query':
            generate = payload.get('generate', False)
            if not isinstance(generate, bool):
                return self.json(422, {'error': 'generate must be true or false'})
            if generate and not GENERATION_LOCK.acquire(blocking=False):
                return self.json(429, {'error': 'One local model request is already running'})
            try:
                response_status, response_data = 200, ENGINE.query(payload.get('question'), payload.get('algorithm', 'hybrid'), payload.get('top_k', 3), generate)
            except (ValueError, TypeError):
                response_status, response_data = 422, {'error': 'Question must be 1–1000 characters; algorithm must be bm25 or hybrid; top_k must be an integer from 1 to 5.'}
            finally:
                if generate:
                    GENERATION_LOCK.release()
            return self.json(response_status, response_data)
        return self.json(404, {'error': 'Not found'})


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True
    max_workers = 16

    def __init__(self, *args, **kwargs):
        self.worker_slots = threading.BoundedSemaphore(self.max_workers)
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        if not self.worker_slots.acquire(blocking=False):
            try:
                request.sendall(b'HTTP/1.0 503 Service Unavailable\r\nContent-Length: 0\r\nConnection: close\r\n\r\n')
            except OSError:
                pass
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.worker_slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.worker_slots.release()

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(10)
        return connection, address


def main():
    parser = argparse.ArgumentParser(description='Run the local Sanad evidence workbench')
    parser.add_argument('--port', type=int, default=8767)
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error('Port must be between 0 and 65535')
    try:
        instance = LocalServer(('127.0.0.1', args.port), Handler)
    except OSError as error:
        parser.exit(2, f'Cannot start Sanad on port {args.port}: {error.strerror}. Try another --port.\n')
    with instance as server:
        print(f'Sanad is available at http://127.0.0.1:{server.server_port}', flush=True)
        print('Local-only, synthetic sources, no paid API calls. Press Ctrl+C to stop.', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
