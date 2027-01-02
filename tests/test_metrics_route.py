"""The dashboard's /metrics route over a real socket: gating, GET-only, live values.

    python -m unittest tests.test_metrics_route -v
"""
import http.client
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch

import dashboard
import metrics_export


class MetricsRoute(unittest.TestCase):

    def setUp(self):
        class Handler(dashboard.Handler):
            def log_message(self, *args):
                pass

        self.server = dashboard.BoundedHTTPServer(('127.0.0.1', 0), Handler)
        self.port = self.server.server_port
        self.host = 'localhost:%d' % self.port
        self.patches = [
            patch.dict(os.environ, {'GROVE_ALLOWED_HOSTS': self.host}),
            patch.object(dashboard, 'args', SimpleNamespace(preview=False), create=True),
        ]
        for item in self.patches:
            item.start()
        Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        for item in reversed(self.patches):
            item.stop()

    def request(self, method='GET', path='/metrics', host=None, headers=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        try:
            connection.putrequest(method, path, skip_host=True)
            connection.putheader('Host', self.host if host is None else host)
            for name, value in (headers or {}).items():
                connection.putheader(name, value)
            if method == 'POST':
                connection.putheader('Content-Length', '0')
            connection.endheaders()
            response = connection.getresponse()
            return response, response.read().decode('utf-8')
        finally:
            connection.close()

    def scrape(self):
        response, body = self.request()
        self.assertEqual(response.status, 200)
        return body

    def test_served_as_prometheus_text_without_caching(self):
        response, body = self.request()
        self.assertEqual(response.status, 200)
        self.assertEqual(response.getheader('Content-Type'), metrics_export.CONTENT_TYPE)
        self.assertEqual(response.getheader('Cache-Control'), 'no-store')
        self.assertIn('# TYPE grove_asks_total counter\n', body)
        self.assertTrue(body.endswith('\n'))

    def dispatch_ask(self, bot):
        """Run a real chat ask through the dispatcher, with a fake model behind it."""
        import memory
        handler = object.__new__(dashboard.Handler)
        replies = []
        handler.reply = lambda obj, code=200: replies.append((code, obj))
        request = {'action': 'ask', 'session': 'metrics-test', 'text': 'hello',
                   'model': 'Auto', 'profile': 'Default', 'speak': False}
        with patch.object(dashboard, 'bot', bot, create=True), \
                patch.object(dashboard, 'args', SimpleNamespace(preview=False), create=True), \
                patch.object(dashboard, 'cfg', {}, create=True), \
                patch.object(dashboard, 'timings', [], create=True), \
                patch.object(memory, 'history_page', lambda path, session, **kw: {'turns': []}):
            handler.dispatch(request)
        return replies

    def test_a_completed_chat_request_moves_the_counter_by_one(self):
        pattern = re.compile(r'^grove_asks_total (\d+)$', re.MULTILINE)
        before = int(pattern.search(self.scrape()).group(1))
        bot = SimpleNamespace(loaded=None, engine=None, db='unused', token_probability=None,
                              ask=lambda text, session, model, profile, routing_id=None: ('Auto', 'an answer'))
        replies = self.dispatch_ask(bot)
        self.assertEqual(len(replies), 1)
        after = int(pattern.search(self.scrape()).group(1))
        self.assertEqual(after, before + 1)

    def test_a_failed_chat_request_is_not_counted(self):
        pattern = re.compile(r'^grove_asks_total (\d+)$', re.MULTILINE)
        before = int(pattern.search(self.scrape()).group(1))

        def failing(text, session, model, profile, routing_id=None):
            raise RuntimeError('model unavailable')

        bot = SimpleNamespace(loaded=None, engine=None, db='unused', token_probability=None, ask=failing)
        with self.assertRaises(RuntimeError):
            self.dispatch_ask(bot)
        after = int(pattern.search(self.scrape()).group(1))
        self.assertEqual(after, before)

    def test_a_foreign_host_is_refused(self):
        response, body = self.request(host='evil.example')
        self.assertEqual(response.status, 403)
        self.assertNotIn('grove_', body)

    def test_post_is_not_served(self):
        response, body = self.request(method='POST', headers={'X-Pi': '1'})
        self.assertEqual(response.status, 403)
        self.assertNotIn('grove_', body)

    def test_an_unknown_metrics_path_is_not_found(self):
        response, _ = self.request(path='/metrics/extra')
        self.assertEqual(response.status, 404)

    def test_preview_requires_credentials_like_every_other_get(self):
        with patch.object(dashboard, 'args', SimpleNamespace(preview=True), create=True):
            response, body = self.request(headers={})
        self.assertEqual(response.status, 401)
        self.assertNotIn('grove_', body)

    def test_a_resident_model_and_its_worker_are_reported(self):
        engine = SimpleNamespace(loaded='qwen', engine=SimpleNamespace(
            proc=SimpleNamespace(pid=os.getpid())))
        with patch.object(dashboard, 'bot', engine, create=True):
            body = self.scrape()
        self.assertIn('grove_model_resident 1\n', body)
        if Path('/proc/self/status').exists():
            self.assertIn('grove_process_resident_memory_bytes{process="model_worker"}', body)

    def test_no_model_loaded_reports_zero_residency(self):
        engine = SimpleNamespace(loaded=None, engine=None)
        with patch.object(dashboard, 'bot', engine, create=True):
            body = self.scrape()
        self.assertIn('grove_model_resident 0\n', body)
        self.assertNotIn('model_worker', body)

    def test_a_missing_inventory_counts_zero_workers(self):
        with tempfile.TemporaryDirectory() as folder:
            cfg = {'cluster_inventory': str(Path(folder) / 'absent.json')}
            with patch.object(dashboard, 'cfg', cfg, create=True):
                body = self.scrape()
        self.assertIn('grove_cluster_workers_configured 0\n', body)

    def test_a_valid_inventory_counts_its_workers(self):
        inventory = {'workers': [
            {'id': 'w1', 'url': 'https://10.0.0.5:8443', 'token_env': 'GROVE_TEST_W1'},
            {'id': 'w2', 'url': 'https://10.0.0.6:8443', 'token_env': 'GROVE_TEST_W2'},
        ]}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'cluster.json'
            path.write_text(json.dumps(inventory))
            with patch.object(dashboard, 'cfg', {'cluster_inventory': str(path)}, create=True):
                body = self.scrape()
        self.assertIn('grove_cluster_workers_configured 2\n', body)

    def test_an_invalid_inventory_omits_the_count_rather_than_reporting_zero(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'cluster.json'
            path.write_text('{"workers": "not a list"}')
            with patch.object(dashboard, 'cfg', {'cluster_inventory': str(path)}, create=True):
                body = self.scrape()
        self.assertNotIn('grove_cluster_workers_configured', body)


if __name__ == '__main__':
    unittest.main()
