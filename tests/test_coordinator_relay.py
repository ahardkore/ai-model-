"""Coordinator relay: fallback client, worker-token auth, endpoint logic."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import urllib.error
from unittest.mock import patch

from coordinator_relay import ask, configured, handle_relay, worker_id_for_token

ENV = {'GROVE_COORDINATOR_URL': 'http://pi5.local:8080/', 'GROVE_WORKER_TOKEN': 'token-zero-w'}


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, count=-1):
        return self.payload


class FakeOpener:
    def __init__(self, payload=None, error=None):
        self.payload = payload
        self.error = error
        self.calls = []

    def __call__(self, request, timeout=None):
        self.calls.append((request, timeout))
        if self.error:
            raise self.error
        return FakeResponse(self.payload)


class ClientTests(unittest.TestCase):
    def test_unconfigured_never_calls_network(self):
        opener = FakeOpener(payload=b'{}')
        self.assertIsNone(ask('hi', opener=opener, environ={}))
        self.assertEqual(opener.calls, [])
        self.assertFalse(configured({}))
        self.assertFalse(configured({'GROVE_COORDINATOR_URL': 'ftp://x', 'GROVE_WORKER_TOKEN': 't'}))

    def test_happy_path_posts_bearer_token(self):
        opener = FakeOpener(payload=json.dumps({'route': 'Chat', 'answer': 'forty-two'}).encode())
        self.assertEqual(ask('meaning?', opener=opener, environ=ENV), ('Coordinator relay', 'forty-two'))
        request, timeout = opener.calls[0]
        self.assertEqual(request.full_url, 'http://pi5.local:8080/worker-relay')
        self.assertEqual(request.headers.get('Authorization'), 'Bearer token-zero-w')
        self.assertEqual(json.loads(request.data), {'text': 'meaning?'})
        self.assertEqual(timeout, 120)

    def test_failures_return_none(self):
        self.assertIsNone(ask('hi', opener=FakeOpener(error=urllib.error.URLError('down')), environ=ENV))
        self.assertIsNone(ask('hi', opener=FakeOpener(payload=b'not json'), environ=ENV))
        self.assertIsNone(ask('hi', opener=FakeOpener(payload=b'{"answer": ""}'), environ=ENV))


class RegistryMixin:
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.inventory = self.root / 'cluster.json'
        self.inventory.write_text(json.dumps({'workers': [dict(
            id='zero-w', url='https://192.0.2.9:9443',
            token_env='GROVE_WORKER_TOKEN_ZERO_W',
            ca_file=str(self.root / 'ca.pem'), test_image_configured=False)]}))
        self.env_file = self.root / 'cluster.env'
        self.env_file.write_text('GROVE_WORKER_TOKEN_ZERO_W=token-zero-w\nOTHER=1\n')


class TokenTests(RegistryMixin, unittest.TestCase):
    def test_token_from_env_file_matches(self):
        self.assertEqual(worker_id_for_token('token-zero-w', self.inventory, self.env_file, {}), 'zero-w')
        self.assertIsNone(worker_id_for_token('wrong-token', self.inventory, self.env_file, {}))

    def test_process_environment_overrides_file(self):
        env = {'GROVE_WORKER_TOKEN_ZERO_W': 'env-token'}
        self.assertEqual(worker_id_for_token('env-token', self.inventory, self.env_file, env), 'zero-w')
        self.assertIsNone(worker_id_for_token('token-zero-w', self.inventory, self.env_file, env))

    def test_missing_inventory_fails_closed(self):
        self.assertIsNone(worker_id_for_token('token-zero-w', self.root / 'absent.json', self.env_file, {}))


class HandleRelayTests(RegistryMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.seen = []

    def fake_ask(self, text, worker_id):
        self.seen.append((text, worker_id))
        return 'Chat', 'the answer'

    def call(self, body, auth='Bearer token-zero-w', ask_fn=None):
        return handle_relay(body, auth, ask_fn or self.fake_ask, self.inventory, self.env_file, {})

    def test_happy_path(self):
        status, payload = self.call(json.dumps({'text': '  nearest planet? '}).encode())
        self.assertEqual(status, 200)
        self.assertEqual(payload, {'route': 'Chat', 'answer': 'the answer'})
        self.assertEqual(self.seen, [('nearest planet?', 'zero-w')])

    def test_auth_required(self):
        body = json.dumps({'text': 'hi'}).encode()
        self.assertEqual(self.call(body, auth=None)[0], 401)
        self.assertEqual(self.call(body, auth='Bearer wrong')[0], 401)
        self.assertEqual(self.seen, [])

    def test_slash_commands_and_bad_bodies_refused(self):
        self.assertEqual(self.call(json.dumps({'text': '/coach skills'}).encode())[0], 400)
        self.assertEqual(self.call(json.dumps({'text': '  '}).encode())[0], 400)
        self.assertEqual(self.call(b'not json')[0], 400)
        self.assertEqual(self.call(b'x' * 32769)[0], 400)
        self.assertEqual(self.seen, [])

    def test_ask_errors_are_mapped_safely(self):
        body = json.dumps({'text': 'hi'}).encode()
        def bad_value(text, worker_id):
            raise ValueError('Enter a message')
        status, payload = self.call(body, ask_fn=bad_value)
        self.assertEqual((status, payload['error']), (400, 'Enter a message'))

        def bad_internal(text, worker_id):
            raise RuntimeError('secret internals')
        status, payload = self.call(body, ask_fn=bad_internal)
        self.assertEqual(status, 500)
        self.assertNotIn('secret', payload['error'])


class AssistantFallbackTests(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        from assistant import Assistant
        self.bot = Assistant(dict(models={}, profiles={'Default': 'style'},
                                  packs_db=str(self.root / 'packs.db'), index=False),
                             self.root / 'a.db')

    def test_plain_question_relays_when_no_local_model(self):
        with patch('coordinator_relay.ask', return_value=('Coordinator relay', 'relayed answer')) as relay:
            route, answer = self.bot.ask('compare the two zorblax settings for my frobnitzle',
                                         'owner', 'Local tools', 'Default')
        self.assertEqual((route, answer), ('Coordinator relay', 'relayed answer'))
        relay.assert_called_once()

    def test_slash_commands_never_relay(self):
        with patch('coordinator_relay.ask', return_value=('Coordinator relay', 'relayed answer')) as relay:
            route, _answer = self.bot.ask('/coach skills', 'owner', 'Local tools', 'Default')
        self.assertEqual(route, 'Reliability tools · explicit request')
        relay.assert_not_called()

    def test_no_relay_keeps_existing_guide(self):
        with patch('coordinator_relay.ask', return_value=None):
            route, answer = self.bot.ask('compare the two zorblax settings for my frobnitzle',
                                         'owner', 'Local tools', 'Default')
        self.assertEqual(route, 'Guide')
        self.assertIn('Select a model', answer)


if __name__ == '__main__':
    unittest.main()
