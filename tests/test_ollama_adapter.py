"""The Ollama adapter must wait for a slow model instead of failing at 180 s."""
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
import socket
import threading
import time
import unittest
from unittest.mock import patch

import ollama88


class Handler(BaseHTTPRequestHandler):
    chunks = []
    delay = 0.0
    status = 200
    payload = None

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        Handler.seen = json.loads(body) if body else None
        if Handler.delay:
            time.sleep(Handler.delay)
        if Handler.payload is not None:
            body = Handler.payload.encode()
            self.send_response(Handler.status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(Handler.status)
        self.send_header('Content-Type', 'application/x-ndjson')
        self.end_headers()
        try:
            for chunk in Handler.chunks:
                self.wfile.write(chunk.encode())
                self.wfile.flush()
        except (BrokenPipeError, ConnectionAbortedError):
            pass


class Adapter(unittest.TestCase):
    def setUp(self):
        Handler.chunks = [json.dumps({'message': {'content': 'hel'}}) + '\n',
                          json.dumps({'message': {'content': 'lo'}}) + '\n',
                          json.dumps({'done': True}) + '\n']
        Handler.delay = 0.0
        Handler.status = 200
        Handler.payload = None
        Handler.request = b'{}'
        Handler.seen = None
        self.server = HTTPServer(('127.0.0.1', 0), Handler)
        self.port = self.server.server_port
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        patcher = patch.object(ollama88, 'HTTPConnection', self.connect)
        patcher.start()
        self.addCleanup(patcher.stop)

    def connect(self, host, port, timeout=None):
        import http.client
        Handler.seen_timeout = timeout
        return http.client.HTTPConnection('127.0.0.1', self.port, timeout=timeout)

    def test_streamed_parts_are_joined(self):
        self.assertEqual(ollama88.complete('m', 'q', '', []), 'hello')

    def test_it_asks_for_a_stream(self):
        ollama88.complete('m', 'q', '', [])
        self.assertTrue(Handler.seen['stream'])

    def test_on_chunk_sees_partial_text(self):
        seen = []
        ollama88.complete('m', 'q', '', [], on_chunk=seen.append)
        self.assertEqual(seen, ['hel', 'hello'])

    def test_a_reply_that_keeps_arriving_is_not_cut_off(self):
        # 1.2 s of streaming would have failed the old 0.5 s socket timeout.
        with patch.dict(os.environ, {'GROVE_OLLAMA_TIMEOUT': '30'}, clear=False):
            Handler.chunks = [json.dumps({'message': {'content': str(i)}}) + '\n' for i in range(6)]
            Handler.chunks.append(json.dumps({'done': True}) + '\n')
            self.assertEqual(ollama88.complete('m', 'q', '', []), '012345')

    def test_a_silent_runtime_reports_how_to_wait_longer(self):
        Handler.delay = 3
        # The knob's own floor is 30 s; patch the resolved value instead.
        with patch.object(ollama88, 'request_timeout', return_value=1):
            start = time.monotonic()
            with self.assertRaises(ValueError) as caught:
                ollama88.complete('m', 'q', '', [])
        self.assertLess(time.monotonic() - start, 3)
        self.assertIn('GROVE_OLLAMA_TIMEOUT', str(caught.exception))
        self.assertIn('ollama ps', str(caught.exception))

    def test_the_timeout_knob_is_validated_and_used(self):
        with patch.dict(os.environ, {'GROVE_OLLAMA_TIMEOUT': '900'}, clear=False):
            self.assertEqual(ollama88.request_timeout(), 900)
            ollama88.complete('m', 'q', '', [])
            self.assertEqual(Handler.seen_timeout, 900)
        with patch.dict(os.environ, {'GROVE_OLLAMA_TIMEOUT': '5'}, clear=False):
            with self.assertRaises(ValueError):
                ollama88.request_timeout()
        with patch.dict(os.environ, {'GROVE_OLLAMA_TIMEOUT': 'lots'}, clear=False):
            with self.assertRaises(ValueError):
                ollama88.request_timeout()

    def test_a_refused_runtime_says_what_to_start(self):
        class Refused:
            sock = None
            def request(self, *args, **kwargs):
                raise ConnectionRefusedError('refused')
            def close(self):
                pass
        with patch.object(ollama88, 'HTTPConnection', lambda *a, **k: Refused()):
            with self.assertRaises(ValueError) as caught:
                ollama88.complete('m', 'q', '', [])
        self.assertIn('not accepting connections', str(caught.exception))

    def test_an_error_status_is_reported(self):
        Handler.status = 404
        Handler.payload = json.dumps({'error': 'model "m" not found'})
        with self.assertRaises(ValueError) as caught:
            ollama88.complete('m', 'q', '', [])
        self.assertIn('not found', str(caught.exception))

    def test_an_inline_error_event_is_reported(self):
        Handler.chunks = [json.dumps({'error': 'out of memory'}) + '\n']
        with self.assertRaises(ValueError) as caught:
            ollama88.complete('m', 'q', '', [])
        self.assertIn('out of memory', str(caught.exception))

    def test_an_empty_stream_is_not_an_answer(self):
        Handler.chunks = [json.dumps({'message': {'content': '  '}}) + '\n',
                          json.dumps({'done': True}) + '\n']
        with self.assertRaises(ValueError) as caught:
            ollama88.complete('m', 'q', '', [])
        self.assertIn('no answer', str(caught.exception))

    def test_unload_asks_the_server_to_drop_the_model(self):
        self.assertTrue(ollama88.unload('qwen2.5:7b'))
        self.assertEqual(Handler.seen['model'], 'qwen2.5:7b')
        self.assertEqual(Handler.seen['keep_alive'], 0)
        self.assertEqual(Handler.seen_timeout, 10)

    def test_unload_failures_are_quiet_false(self):
        self.assertFalse(ollama88.unload(''))
        with patch.object(ollama88, 'HTTPConnection', side_effect=OSError('down')):
            self.assertFalse(ollama88.unload('qwen2.5:7b'))


if __name__ == '__main__':
    unittest.main()
