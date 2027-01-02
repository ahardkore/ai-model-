"""Ollama endpoint exposure and the version floor.

The version probe is tested against a real HTTP server on 127.0.0.1, so the
bounded read and the error paths run for real. Nothing leaves the machine.

    python -m unittest tests.test_ollama_exposure -v
"""
import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

import grove_doctor
import ollama_exposure


class FakeOllama(BaseHTTPRequestHandler):
    """Serves whatever the test set in ``routes`` for each path."""

    routes = {}

    def do_GET(self):
        status, body = self.routes.get(self.path, (404, b'{}'))
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class VersionProbeTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), FakeOllama)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        FakeOllama.routes = {}

    def probe(self):
        return ollama_exposure.probe_version('127.0.0.1', self.port, timeout=2)

    def test_reads_the_reported_version(self):
        FakeOllama.routes = {'/api/version': (200, b'{"version":"0.40.26"}')}
        self.assertEqual(self.probe(), '0.40.26')

    def test_refuses_a_non_200_answer(self):
        FakeOllama.routes = {'/api/version': (500, b'{"version":"0.40.26"}')}
        self.assertIsNone(self.probe())

    def test_refuses_a_body_that_is_not_json(self):
        FakeOllama.routes = {'/api/version': (200, b'<html>not ollama</html>')}
        self.assertIsNone(self.probe())

    def test_refuses_a_json_value_that_is_not_an_object(self):
        FakeOllama.routes = {'/api/version': (200, b'["0.40.26"]')}
        self.assertIsNone(self.probe())

    def test_refuses_a_version_that_is_not_a_version(self):
        FakeOllama.routes = {'/api/version': (200, b'{"version":"banana"}')}
        self.assertIsNone(self.probe())

    def test_refuses_an_oversized_body(self):
        big = b'{"version":"0.40.26","pad":"' + b'x' * ollama_exposure.MAX_BODY + b'"}'
        FakeOllama.routes = {'/api/version': (200, big)}
        self.assertIsNone(self.probe())

    def test_unreachable_server_is_unknown_not_an_error(self):
        with ThreadingHTTPServer(('127.0.0.1', 0), FakeOllama) as closed:
            port = closed.server_address[1]
        self.assertIsNone(ollama_exposure.probe_version('127.0.0.1', port, timeout=0.5))


class ParseVersionTest(unittest.TestCase):

    def test_accepts_plain_and_prefixed_versions(self):
        self.assertEqual(ollama_exposure.parse_version('0.31.2'), (0, 31, 2))
        self.assertEqual(ollama_exposure.parse_version('v0.40.26'), (0, 40, 26))
        self.assertEqual(ollama_exposure.parse_version(' 0.31.2-rc1 '), (0, 31, 2))

    def test_rejects_everything_else(self):
        for text in ('0.31', '', None, 12, 'banana', '0.31.2.1', '1.x.0'):
            self.assertIsNone(ollama_exposure.parse_version(text), text)


class LoopbackTest(unittest.TestCase):

    def test_loopback_forms(self):
        for host in ('127.0.0.1', '127.3.4.5', '::1', '[::1]', 'localhost', 'LOCALHOST',
                     '::ffff:127.0.0.1'):
            self.assertTrue(ollama_exposure.is_loopback(host), host)

    def test_anything_else_is_not_loopback(self):
        for host in ('0.0.0.0', '192.168.1.20', '10.0.0.5', '::', 'pi.local',
                     'example.com', '', None, 'localhost.example.com'):
            self.assertFalse(ollama_exposure.is_loopback(host), host)


class AssessTest(unittest.TestCase):

    def test_clean_endpoint_has_no_problems(self):
        self.assertEqual(ollama_exposure.assess('127.0.0.1', '0.40.26'), [])

    def test_exposed_endpoint(self):
        self.assertEqual(ollama_exposure.assess('0.0.0.0', None), ['exposed'])

    def test_version_below_the_floor(self):
        self.assertEqual(ollama_exposure.assess('127.0.0.1', '0.31.1'), ['old'])

    def test_version_at_the_floor_is_fine(self):
        self.assertEqual(ollama_exposure.assess('127.0.0.1', '0.31.2'), [])

    def test_unknown_version_is_not_called_old(self):
        self.assertEqual(ollama_exposure.assess('127.0.0.1', None), [])

    def test_both_problems_can_appear_together(self):
        self.assertEqual(ollama_exposure.assess('192.168.1.9', '0.30.0'), ['exposed', 'old'])


class ReportTest(unittest.TestCase):

    def test_default_endpoint_is_loopback_and_makes_no_request(self):
        env = {k: v for k, v in os.environ.items()
               if k not in ('GROVE_OLLAMA_HOST', 'GROVE_OLLAMA_PORT')}
        with patch.dict(os.environ, env, clear=True), \
                patch.object(ollama_exposure, 'probe_version') as probe:
            report = ollama_exposure.report(probe=False)
        probe.assert_not_called()
        self.assertEqual(report['host'], '127.0.0.1')
        self.assertTrue(report['loopback'])
        self.assertEqual(report['problems'], [])

    def test_configured_host_is_reported_as_exposed(self):
        with patch.dict(os.environ, {'GROVE_OLLAMA_HOST': '0.0.0.0',
                                     'GROVE_OLLAMA_PORT': '11434'}):
            report = ollama_exposure.report(probe=False)
        self.assertEqual(report['host'], '0.0.0.0')
        self.assertFalse(report['loopback'])
        self.assertEqual(report['problems'], ['exposed'])


class DoctorWiringTest(unittest.TestCase):

    def test_recommendations_name_both_problems(self):
        items = grove_doctor.recommend({'ollama_exposure': {'problems': ['exposed', 'old']}})
        keys = [item['key'] for item in items]
        self.assertIn('ollama_exposed', keys)
        self.assertIn('ollama_old', keys)

    def test_clean_report_adds_no_ollama_advice(self):
        items = grove_doctor.recommend({'ollama_exposure': {'problems': []}})
        self.assertFalse([i for i in items if i['key'].startswith('ollama_')])

    def test_exposed_advice_points_at_the_docs(self):
        text = grove_doctor.RECOMMENDATIONS['ollama_exposed']
        self.assertIn('127.0.0.1', text)
        self.assertIn('docs/ARCHITECTURE.md', text)

    def test_summary_shows_the_endpoint_and_flags_exposure(self):
        report = {'ollama_exposure': {'host': '0.0.0.0', 'port': 11434, 'loopback': False,
                                      'version': '0.40.26', 'problems': ['exposed']}}
        line = [l for l in grove_doctor.summary(report) if 'ollama endpoint' in l]
        self.assertEqual(len(line), 1)
        self.assertIn('NOT loopback', line[0])
        self.assertIn('version 0.40.26', line[0])
        self.assertTrue(all(ord(ch) < 128 for text in grove_doctor.summary(report) for ch in text))

    def test_summary_without_a_version_says_so(self):
        report = {'ollama_exposure': {'host': '127.0.0.1', 'port': 11434, 'loopback': True,
                                      'version': None, 'problems': []}}
        line = [l for l in grove_doctor.summary(report) if 'ollama endpoint' in l][0]
        self.assertIn('version not reported', line)


if __name__ == '__main__':
    unittest.main()
