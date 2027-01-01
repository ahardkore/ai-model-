"""LAMQ (LookAtMyQuant) adapter: a fake ``lamq serve`` over real HTTP.

The point of the backend is that Grove's RAM stops being the constraint:
weights stay in the lamq serve process (preset-capped streaming or another
machine), so these tests run the whole path — settings location ->
Assistant -> lamq88 -> OpenAI-compatible SSE — against a stdlib fake server.
"""
import json
import os
import socket
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import lamq88


def sse_chunk(delta=None, finish=None):
    choice = {'index': 0, 'delta': delta or {}, 'finish_reason': finish}
    return 'data: ' + json.dumps({'object': 'chat.completion.chunk', 'choices': [choice]}) + '\n\n'


class Handler(BaseHTTPRequestHandler):
    # mode: 'sse' (LAMQ-style reasoning/content deltas), 'json' (non-streaming
    # fallback), 'error', 'reasoning-only', 'truncated'
    mode = 'sse'
    contents = ['hel', 'lo']
    status = 200
    served_models = ['test-model']
    seen = None
    seen_auth = None
    seen_path = None

    def log_message(self, *args):
        pass

    def do_GET(self):
        Handler.seen_path = self.path
        if self.path == '/v1/models':
            body = json.dumps({'object': 'list', 'data': [
                {'id': mid, 'object': 'model'} for mid in Handler.served_models]}).encode()
        elif self.path in ('/health', '/v1/health'):
            body = json.dumps({'status': 'ok'}).encode()
        else:
            body = b'{}'
            self.send_response(404)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        Handler.seen = json.loads(body) if body else None
        Handler.seen_auth = self.headers.get('Authorization')
        Handler.seen_path = self.path
        if Handler.mode == 'error':
            body = json.dumps({'error': {'message': 'model is busy', 'type': 'server_overloaded'}}).encode()
            self.send_response(503)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if Handler.mode == 'json':
            body = json.dumps({'object': 'chat.completion', 'choices': [{
                'index': 0,
                'message': {'role': 'assistant', 'content': 'json answer',
                            'reasoning_content': 'hidden thinking'},
                'finish_reason': 'stop'}]}).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(Handler.status)
        self.send_header('Content-Type', 'text/event-stream')
        self.end_headers()
        try:
            self.wfile.write(sse_chunk({'role': 'assistant', 'content': ''}).encode())
            if Handler.mode == 'reasoning-only':
                self.wfile.write(sse_chunk({'reasoning_content': 'thinking aloud'}).encode())
                self.wfile.write(sse_chunk({}, finish='stop').encode())
                self.wfile.write(b'data: [DONE]\n\n')
                self.wfile.flush()
                return
            self.wfile.write(sse_chunk({'reasoning_content': 'plan: answer politely'}).encode())
            for chunk in Handler.contents:
                self.wfile.write(sse_chunk({'content': chunk}).encode())
                self.wfile.flush()
            if Handler.mode == 'truncated':
                return  # close without finish/[DONE]
            self.wfile.write(sse_chunk({}, finish='stop').encode())
            self.wfile.write(b'data: [DONE]\n\n')
            self.wfile.flush()
        except (BrokenPipeError, ConnectionAbortedError):
            pass


class FakeLamq(unittest.TestCase):
    def setUp(self):
        Handler.mode = 'sse'
        Handler.contents = ['hel', 'lo']
        Handler.status = 200
        Handler.served_models = ['test-model']
        Handler.seen = None
        Handler.seen_auth = None
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.port = self.server.server_port
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = 'http://127.0.0.1:%d' % self.port

    def location(self, model='test-model'):
        return '%s/%s' % (self.base, model)


class ParseLocation(unittest.TestCase):
    def test_local_default(self):
        with patch.dict(os.environ, {}, clear=True):
            base, model = lamq88.parse_location('Gemma-4-26B-A4B-LookAtMyQuant-7.0GB')
        self.assertEqual(base, ('http', '127.0.0.1', 8080, ''))
        self.assertEqual(model, 'Gemma-4-26B-A4B-LookAtMyQuant-7.0GB')

    def test_empty_remainder_means_discover(self):
        with patch.dict(os.environ, {}, clear=True):
            _base, model = lamq88.parse_location('')
        self.assertIsNone(model)

    def test_url_with_huggingface_model_path(self):
        base, model = lamq88.parse_location(
            'http://192.168.1.20:8080/shinmegamiboson/Qwen4-35B-A3B-LookAtMyQuant-11.8GB')
        self.assertEqual(base, ('http', '192.168.1.20', 8080, ''))
        self.assertEqual(model, 'shinmegamiboson/Qwen4-35B-A3B-LookAtMyQuant-11.8GB')

    def test_url_without_model_discovers(self):
        base, model = lamq88.parse_location('http://mac.local:9000')
        self.assertEqual(model, None)

    def test_env_endpoint(self):
        with patch.dict(os.environ, {'GROVE_LAMQ_PORT': '19090'}, clear=True):
            base, _model = lamq88.parse_location('m')
        self.assertEqual(base[2], 19090)
        with patch.dict(os.environ, {'GROVE_LAMQ_URL': 'https://proxy.example:8443/lamq'}, clear=True):
            base, _model = lamq88.parse_location('m')
        self.assertEqual(base, ('https', 'proxy.example', 8443, '/lamq'))

    def test_rejects_bad_locations(self):
        for bad in ('ftp://host/model', 'http://user:pass@host/model',
                    'model with spaces', '//host/model'):
            with self.assertRaises(ValueError, msg=bad):
                lamq88.parse_location(bad)


class Complete(FakeLamq):
    def test_streamed_content_joined_reasoning_separated(self):
        seen = []
        answer = lamq88.complete(self.location(), 'q', 'policy', [], on_chunk=seen.append)
        self.assertEqual(answer, 'hello')
        self.assertEqual(seen, ['hel', 'hello'])  # reasoning never reaches on_chunk
        self.assertEqual(Handler.seen['model'], 'test-model')
        self.assertTrue(Handler.seen['stream'])
        self.assertEqual(Handler.seen['temperature'], 0)
        self.assertEqual(Handler.seen['max_tokens'], lamq88.DEFAULT_OUTPUT)
        self.assertEqual(Handler.seen['messages'][0], {'role': 'system', 'content': 'policy'})
        self.assertNotIn('num_ctx', Handler.seen)  # server-side --context owns this

    def test_bare_server_url_discovers_served_model(self):
        Handler.served_models = ['only-model']
        lamq88.complete(self.base, 'q', '', [])
        self.assertEqual(Handler.seen['model'], 'only-model')

    def test_non_streaming_json_fallback(self):
        Handler.mode = 'json'
        self.assertEqual(lamq88.complete(self.location(), 'q', '', []), 'json answer')

    def test_reasoning_only_is_not_an_answer(self):
        Handler.mode = 'reasoning-only'
        with self.assertRaises(ValueError) as caught:
            lamq88.complete(self.location(), 'q', '', [])
        self.assertIn('only reasoning', str(caught.exception))

    def test_truncated_stream_is_not_an_answer(self):
        Handler.mode = 'truncated'
        with self.assertRaises(ValueError) as caught:
            lamq88.complete(self.location(), 'q', '', [])
        self.assertIn('before completion', str(caught.exception))

    def test_error_status_surfaces_server_message(self):
        Handler.mode = 'error'
        with self.assertRaises(ValueError) as caught:
            lamq88.complete(self.location(), 'q', '', [])
        self.assertIn('model is busy', str(caught.exception))

    def test_api_key_header_from_env(self):
        with patch.dict(os.environ, {'GROVE_LAMQ_API_KEY': 'secret-token'}, clear=False):
            lamq88.complete(self.location(), 'q', '', [])
        self.assertEqual(Handler.seen_auth, 'Bearer secret-token')

    def test_reasoning_effort_env_forwarded_and_validated(self):
        with patch.dict(os.environ, {'GROVE_LAMQ_REASONING_EFFORT': 'low'}, clear=False):
            lamq88.complete(self.location(), 'q', '', [])
        self.assertEqual(Handler.seen['reasoning_effort'], 'low')
        with patch.dict(os.environ, {'GROVE_LAMQ_REASONING_EFFORT': 'ludicrous'}, clear=False):
            with self.assertRaises(ValueError):
                lamq88.complete(self.location(), 'q', '', [])

    def test_timeout_knob_validated(self):
        with patch.dict(os.environ, {'GROVE_LAMQ_TIMEOUT': '900'}, clear=False):
            self.assertEqual(lamq88.request_timeout(), 900)
        with patch.dict(os.environ, {'GROVE_LAMQ_TIMEOUT': '5'}, clear=False):
            with self.assertRaises(ValueError):
                lamq88.request_timeout()

    def test_refused_server_says_what_to_start(self):
        probe = socket.socket()
        probe.bind(('127.0.0.1', 0))
        dead_port = probe.getsockname()[1]
        probe.close()
        with self.assertRaises(ValueError) as caught:
            lamq88.complete('http://127.0.0.1:%d/model' % dead_port, 'q', '', [])
        self.assertIn('lamq serve', str(caught.exception))

    def test_models_and_health(self):
        self.assertEqual(lamq88.models(self.base), ['test-model'])
        self.assertTrue(lamq88.health(self.base))
        self.assertEqual(Handler.seen_path, '/health')


class Profiles(unittest.TestCase):
    def test_known_lamq_builds_have_streaming_floors(self):
        from chat_model_setup import GIB, model_profile
        profile = model_profile('lamq:Gemma-4-26B-A4B-LookAtMyQuant-7.0GB')
        self.assertEqual(profile['min_memory_bytes'], 4 * GIB)
        self.assertTrue(profile['autonomy_coding'])
        profile = model_profile('lamq:shinmegamiboson/Qwen4-35B-A3B-LookAtMyQuant-3.5-17.1GB')
        self.assertEqual(profile['min_memory_bytes'], 4 * GIB)

    def test_remote_lamq_worker_has_no_coordinator_memory_minimum(self):
        profile = __import__('chat_model_setup').model_profile(
            'lamq:http://192.168.1.20:8080/Gemma-4-26B-A4B-LookAtMyQuant-7.0GB')
        self.assertEqual(profile['min_memory_bytes'], 0)

    def test_unknown_and_bare_lamq_have_no_profile(self):
        from chat_model_setup import model_profile
        self.assertIsNone(model_profile('lamq:someone/else'))
        self.assertIsNone(model_profile('lamq:'))

    def test_autonomy_accepts_lamq_as_coding_model(self):
        from autonomy_runtime import coding_model
        self.assertTrue(coding_model('L', {'L': 'lamq:Gemma-4-26B-A4B-LookAtMyQuant-7.0GB'}))
        self.assertTrue(coding_model('L', {'L': 'lamq:http://worker:8080/model'}))


class AssistantWiring(FakeLamq):
    def setUp(self):
        super().setUp()
        from assistant import Assistant
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        cfg = {'models': {'LAMQ chat': 'lamq:' + self.location(),
                          'LAMQ worker': 'lamq:' + self.base},
               'profiles': {'Default': ''}, 'index': False}
        self.bot = Assistant(cfg, str(Path(self.tmp.name) / 'assistant.db'))

    def test_chat_answer_routes_to_lamq(self):
        route, answer = self.bot._model_answer('LAMQ chat', 'hello?', 'policy', [], 'Default', '')
        self.assertEqual((route, answer), ('LAMQ chat', 'hello'))

    def test_bare_worker_url_discovers_model(self):
        route, answer = self.bot._model_answer('LAMQ worker', 'hello?', 'policy', [], 'Default', '')
        self.assertEqual(answer, 'hello')

    def test_code_completion_routes_to_lamq(self):
        answer = self.bot._code_completion('LAMQ chat', 'lamq:' + self.location(),
                                           'policy', 'prompt')
        self.assertEqual(answer, 'hello')

    def test_writing_draft_routes_to_lamq(self):
        self.assertEqual(self.bot.draft_writing('LAMQ chat', 'next scene', 'notes', 'excerpt'), 'hello')

    def test_load_engine_refuses_lamq_cleanly(self):
        with self.assertRaises(ValueError) as caught:
            self.bot.load_engine('LAMQ chat')
        self.assertIn('do not load a local engine', str(caught.exception))


class ClusterBackend(FakeLamq):
    def test_lamq_worker_executes_inference_job(self):
        from cluster_worker import Worker
        with tempfile.TemporaryDirectory() as folder:
            worker = Worker(Path(folder) / 'state', ['test-model'], backend='lamq')
            with patch.dict(os.environ, {'GROVE_LAMQ_URL': self.base}, clear=False):
                with patch.object(lamq88, 'complete', return_value='remote answer') as complete:
                    result = worker.execute({'kind': 'inference', 'model': 'test-model',
                                             'question': 'q', 'policy': 'p'})
            self.assertEqual(result, {'content': 'remote answer'})
            self.assertEqual(complete.call_args[0][:2], ('test-model', 'q'))

    def test_preflight_reports_lamq_models_ready(self):
        from worker_preflight import local
        with tempfile.TemporaryDirectory() as folder:
            with patch.dict(os.environ, {'GROVE_LAMQ_URL': self.base}, clear=False):
                report = local(Path(folder), ['shinmegamiboson/test-model'], backend='lamq')
        self.assertTrue(report['models_ready'])  # basename match counts
        self.assertIn('lamq-serve', report['dependencies'])

    def test_guided_setup_checks_lamq_server_before_writing_identity(self):
        import cluster_setup

        def fake_run(cmd, **kwargs):
            args = [str(part) for part in cmd]
            if 'openssl' in args[0]:
                Path(args[args.index('-out') + 1]).write_text('CERT')
                Path(args[args.index('-keyout') + 1]).write_text('KEY')

            class Result:
                returncode = 0
                stdout = ''
                stderr = ''
            return Result()

        with tempfile.TemporaryDirectory() as home:
            with patch.dict(os.environ, {'GROVE_LAMQ_URL': self.base}, clear=False):
                with patch.object(cluster_setup.subprocess, 'run', side_effect=fake_run):
                    cluster_setup.setup_worker(
                        'lamq-mac', '127.0.0.1', 8091, Path(home),
                        ['owner/test-model'], '', enable=False, backend='lamq')
                    unit = (Path(home) / '.config/systemd/user'
                            / 'grove-worker-lamq-mac.service').read_text()
                    self.assertIn('"--backend"', unit)
                    self.assertIn('"lamq"', unit)
                    with self.assertRaises(ValueError) as caught:
                        cluster_setup.setup_worker(
                            'lamq-bad', '127.0.0.1', 8092, Path(home),
                            ['nope'], '', enable=False, backend='lamq')
                    self.assertIn('must match lamq serve', str(caught.exception))
                    self.assertFalse((Path(home) / '.config/grove/workers/lamq-bad').exists())


if __name__ == '__main__':
    unittest.main()
