"""HTTP-level hardening: one Host, honest Content-Length, named upload headers.

These run against a real BoundedHTTPServer on an ephemeral port, because the
bugs they cover live in http.server's parsing rather than in our handlers:
email.message returns None for a missing header and keeps every duplicate, so
a naive ``self.headers['X']`` either crashes or silently picks the first one.
"""
import json
import os
import socket
from threading import Thread
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import dashboard


def exchange(port, request, limit=8192):
    """Send raw bytes and return (status line, body). http.client normalises
    headers, which is exactly what these tests must not do."""
    connection = socket.create_connection(('127.0.0.1', port), timeout=10)
    connection.sendall(request)
    data = b''
    try:
        while b'\r\n\r\n' not in data:
            chunk = connection.recv(4096)
            if not chunk:
                break
            data += chunk
        head, _, body = data.partition(b'\r\n\r\n')
        connection.settimeout(2)
        try:
            while len(body) < limit:
                chunk = connection.recv(4096)
                if not chunk:
                    break
                body += chunk
        except socket.timeout:
            pass
    finally:
        connection.close()
    return head.split(b'\r\n')[0].decode(), body.decode(errors='replace')


class Hardening(unittest.TestCase):
    def setUp(self):
        calls = []

        class Handler(dashboard.Handler):
            def log_message(self, *args):
                pass

            def get_authorized(self):
                self.reply({'served': True})

            def dispatch(self, request):
                calls.append(request)
                return self.reply({'accepted': True})

        self.calls = calls
        self.server = dashboard.BoundedHTTPServer(('127.0.0.1', 0), Handler)
        self.port = self.server.server_port
        self.host = f'localhost:{self.port}'
        self.environment = patch.dict(os.environ, {'GROVE_ALLOWED_HOSTS': self.host})
        self.environment.start()
        self.arguments = patch.object(dashboard, 'args', SimpleNamespace(preview=False), create=True)
        self.arguments.start()
        Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.environment.stop()
        self.arguments.stop()

    def get(self, extra=b'', host=None):
        host = self.host if host is None else host
        head = b'GET /status HTTP/1.1\r\n' + (b'Host: ' + host.encode() + b'\r\n' if host else b'') + extra + b'\r\n'
        return exchange(self.port, head)

    def post(self, path='/api', body=b'{}', headers=None):
        lines = [b'POST ' + path.encode() + b' HTTP/1.1', b'Host: ' + self.host.encode(), b'X-Pi: 1']
        for name, value in (headers if headers is not None else [('Content-Length', str(len(body)))]):
            lines.append(name.encode() + b': ' + value.encode())
        return exchange(self.port, b'\r\n'.join(lines) + b'\r\n\r\n' + body)

    def test_a_single_matching_host_is_served(self):
        status, body = self.get()
        self.assertIn('200', status)
        self.assertIn('served', body)

    def test_duplicate_host_is_rejected_whichever_one_looks_valid(self):
        for pair in (('localhost:8080', 'evil.example'), ('evil.example', 'localhost:8080')):
            with self.subTest(pair=pair):
                status, _ = self.get(extra=b'Host: ' + pair[0].encode() + b'\r\n', host=pair[1])
                self.assertIn('400', status)

    def test_missing_and_foreign_hosts_are_refused(self):
        self.assertIn('403', self.get(host='')[0])          # no Host at all
        self.assertIn('403', self.get(host='attacker.example')[0])
        self.assertIn('403', self.get(host='evillocalhost')[0])

    def test_origin_must_match_the_host(self):
        self.assertIn('403', self.get(extra=b'Origin: http://evil.example\r\n')[0])
        self.assertIn('403', self.get(extra=b'Origin: http://evil.example:99\r\n')[0])
        # The origin check is about the authority, not the scheme: a page on the
        # same host:port is trusted however the browser labelled it.
        for scheme in (b'http', b'https'):
            self.assertIn('200', self.get(extra=b'Origin: ' + scheme + b'://' + self.host.encode() + b'\r\n')[0])

    def test_content_length_must_be_present_whole_and_positive(self):
        cases = {
            b'': 'Missing Content-Length',
            b'Content-Length: abc\r\n': 'whole number',
            b'Content-Length: 0\r\n': 'greater than zero',
            b'Content-Length: -5\r\n': 'greater than zero',
            b'Content-Length: 20000000\r\n': 'Request too large (limit 16777216 bytes)',
        }
        for header, expected in cases.items():
            with self.subTest(header=header):
                status, body = exchange(self.port, b'POST /api HTTP/1.1\r\nHost: ' + self.host.encode()
                                        + b'\r\nX-Pi: 1\r\n' + header + b'\r\n')
                self.assertIn('400', status)
                self.assertIn(expected, body)
                self.assertNotIn('Traceback', body)
                self.assertNotIn('invalid literal', body)
        self.assertEqual(self.calls, [])

    def test_uploads_name_their_headers_instead_of_leaking_a_type_error(self):
        session = b'X-Session: owner\r\n'
        cases = {
            session + b'X-Book: a.txt\r\n': 'Missing Content-Length',
            session + b'Content-Length: 5\r\n': 'Missing X-Book header',
            session + b'Content-Length: 5\r\nX-Book:\r\n': 'Missing X-Book header',
            session + b'Content-Length: 5\r\nX-Book: ..\r\n': 'must be a file name',
            b'Content-Length: 5\r\nX-Book: a.txt\r\n': 'nonempty session name',
        }
        for headers, expected in cases.items():
            with self.subTest(headers=headers):
                status, body = exchange(self.port, b'POST /book HTTP/1.1\r\nHost: ' + self.host.encode()
                                        + b'\r\nX-Pi: 1\r\n' + headers + b'\r\n' + b'hello')
                self.assertIn('400', status)
                self.assertIn(expected, body)
                self.assertNotIn('NoneType', body)


if __name__ == '__main__':
    unittest.main()
