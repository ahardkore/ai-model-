"""The wake-word route over a real socket: /status field and the wakeWord action.

Uses fake detectors and sources, so it needs no microphone and no model.

    python -m unittest tests.test_wake_route -v
"""
import http.client
import json
import os
import tempfile
import unittest
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch

import dashboard
import wake_word


class BlockingSource:
    """Blocks in read() until closed, like arecord with no audio."""

    def __init__(self):
        self._closed = threading_event()
        self.closed = False

    def read(self):
        self._closed.wait(5)
        return b''

    def close(self):
        self.closed = True
        self._closed.set()


class FakeDetector:
    def score(self, frame):
        return 0.0

    def close(self):
        pass


def threading_event():
    import threading
    return threading.Event()


def enabled_settings(root):
    for name in ('wake.onnx', 'mel.onnx', 'embed.onnx'):
        (root / name).write_bytes(b'x')
    return {'wake_word': dict(enabled=True, accept_licence=True, model='wake.onnx',
                              melspectrogram='mel.onnx', embedding='embed.onnx')}


class WakeRoute(unittest.TestCase):

    def setUp(self):
        class Handler(dashboard.Handler):
            def log_message(self, *args):
                pass

        self.root = Path(tempfile.mkdtemp())
        self.server = dashboard.BoundedHTTPServer(('127.0.0.1', 0), Handler)
        self.port = self.server.server_port
        self.host = 'localhost:%d' % self.port
        self.listener = self.make_listener()
        self.patches = [
            patch.dict(os.environ, {'GROVE_ALLOWED_HOSTS': self.host}),
            patch.object(dashboard, 'args', SimpleNamespace(preview=False), create=True),
            patch.object(dashboard, 'cfg', {'models': {}, 'profiles': {}}, create=True),
            patch.object(dashboard, 'wake_listener', self.listener),
        ]
        for item in self.patches:
            item.start()
        Thread(target=self.server.serve_forever, daemon=True).start()
        self.listener.start()
        self.assertTrue(wake_word_wait(lambda: self.listener.status()['state'] == wake_word.LISTENING))

    def tearDown(self):
        self.listener.stop()
        self.server.shutdown()
        self.server.server_close()
        for item in reversed(self.patches):
            item.stop()

    def make_listener(self):
        config = wake_word.load_config(enabled_settings(self.root), root=self.root)
        return wake_word.Listener(config, on_trigger=lambda: {}, open_detector=FakeDetector,
                                  open_source=BlockingSource)

    def post(self, body):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        try:
            data = json.dumps(body).encode('utf-8')
            connection.putrequest('POST', '/api', skip_host=True)
            connection.putheader('Host', self.host)
            connection.putheader('X-Pi', '1')
            connection.putheader('Content-Type', 'application/json')
            connection.putheader('Content-Length', str(len(data)))
            connection.endheaders()
            connection.send(data)
            response = connection.getresponse()
            return response.status, json.loads(response.read().decode('utf-8') or '{}')
        finally:
            connection.close()

    def test_the_off_switch_pauses_over_the_route_and_the_on_switch_resumes(self):
        status, payload = self.post({'action': 'wakeWord', 'session': 'Default', 'on': False})
        self.assertEqual(status, 200)
        self.assertEqual(payload['wake']['state'], wake_word.PAUSED)
        self.assertFalse(self.listener.holds_microphone())
        status, payload = self.post({'action': 'wakeWord', 'session': 'Default', 'on': True})
        self.assertEqual(status, 200)
        self.assertTrue(wake_word_wait(lambda: self.listener.status()['state'] == wake_word.LISTENING))

    def test_a_non_boolean_switch_is_refused_as_a_bad_request(self):
        status, payload = self.post({'action': 'wakeWord', 'session': 'Default', 'on': 'false'})
        self.assertEqual(status, 400)
        self.assertIn('true or false', payload['error'])
        self.assertEqual(self.listener.status()['state'], wake_word.LISTENING)

    def test_a_missing_switch_is_refused_by_validation(self):
        status, payload = self.post({'action': 'wakeWord', 'session': 'Default'})
        self.assertEqual(status, 400)
        self.assertEqual(payload.get('code'), 'invalid_request')
        self.assertEqual(payload.get('field'), 'on')

    def test_the_status_route_never_reports_the_model_path(self):
        wake = dashboard.wake_status()
        self.assertTrue(wake['enabled'])
        self.assertEqual(wake['model'], 'wake.onnx')
        self.assertNotIn(str(self.root), json.dumps(wake))

    def test_get_status_carries_the_wake_field_without_the_model_path(self):
        studio = SimpleNamespace(root=self.root, status=lambda **kwargs: {'running': False})
        with patch.object(dashboard, 'studio', studio, create=True), \
             patch.object(dashboard, 'status', lambda: {}), \
             patch('chat_model_setup.register', lambda *args: None), \
             patch('politeness.snapshot', lambda: {}):
            connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
            try:
                connection.putrequest('GET', '/status', skip_host=True)
                connection.putheader('Host', self.host)
                connection.endheaders()
                response = connection.getresponse()
                raw = response.read().decode('utf-8')
            finally:
                connection.close()
        self.assertEqual(response.status, 200, raw[:300])
        payload = json.loads(raw)
        self.assertEqual(payload['wake']['state'], wake_word.LISTENING)
        self.assertTrue(payload['wake']['enabled'])
        self.assertNotIn(str(self.root), raw)


def wake_word_wait(condition, timeout=3):
    import time
    deadline = time.monotonic() + timeout
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.01)
    return condition()


if __name__ == '__main__':
    unittest.main()
