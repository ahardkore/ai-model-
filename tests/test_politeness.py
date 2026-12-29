"""Tranche 4: fetch pacing, backoff, telemetry, and fetcher wiring (#89/#98)."""
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import internet
import politeness
import web_access
from politeness import FetchStats, Pacer


class PacerTests(unittest.TestCase):
    def test_slots_are_reserved_per_host(self):
        now = [100.0]
        sleeps = []
        pacer = Pacer(min_interval=0.25, clock=lambda: now[0],
                      sleeper=lambda s: sleeps.append(s))
        self.assertEqual(pacer.wait('Example.COM'), 0.0)
        now[0] += 0.1
        self.assertAlmostEqual(pacer.wait('example.com'), 0.15)
        self.assertEqual(pacer.wait('other.host'), 0.0)  # hosts are independent
        now[0] += 1.0
        self.assertEqual(pacer.wait('example.com'), 0.0)  # slot long past
        self.assertEqual(len(sleeps), 1)

    def test_empty_host_never_waits(self):
        pacer = Pacer(min_interval=5.0, sleeper=lambda s: self.fail('slept'))
        self.assertEqual(pacer.wait(''), 0.0)
        self.assertEqual(pacer.wait(None), 0.0)


class BackoffTests(unittest.TestCase):
    def test_exponential_growth_and_cap(self):
        self.assertEqual(politeness.backoff_seconds(0), 0.5)
        self.assertEqual(politeness.backoff_seconds(1), 1.0)
        self.assertEqual(politeness.backoff_seconds(2), 2.0)
        self.assertEqual(politeness.backoff_seconds(10), 8.0)

    def test_retry_after_honored_but_bounded(self):
        self.assertEqual(politeness.backoff_seconds(0, retry_after=3), 3.0)
        self.assertEqual(politeness.backoff_seconds(0, retry_after=9999), 60.0)
        self.assertEqual(politeness.backoff_seconds(0, retry_after=-5), 0.0)
        self.assertEqual(politeness.backoff_seconds(0, retry_after='soon'), 0.5)

    def test_parse_retry_after_delta_and_date(self):
        self.assertEqual(politeness.parse_retry_after('120'), 120.0)
        self.assertIsNone(politeness.parse_retry_after('garbage'))
        self.assertIsNone(politeness.parse_retry_after(None))
        self.assertIsNone(politeness.parse_retry_after(''))
        now = datetime(2026, 12, 29, 12, 0, 0, tzinfo=timezone.utc)
        future = (now + timedelta(seconds=90)).strftime('%a, %d %b %Y %H:%M:%S GMT')
        self.assertEqual(politeness.parse_retry_after(future, now=now), 90.0)
        past = (now - timedelta(seconds=90)).strftime('%a, %d %b %Y %H:%M:%S GMT')
        self.assertEqual(politeness.parse_retry_after(past, now=now), 0.0)

    def test_retryable_statuses(self):
        for status in (408, 425, 429, 500, 502, 503, 504):
            self.assertTrue(politeness.is_retryable_status(status), status)
        for status in (200, 301, 400, 401, 403, 404, 422):
            self.assertFalse(politeness.is_retryable_status(status), status)


class FetchStatsTests(unittest.TestCase):
    def test_counts_latency_and_bytes(self):
        stats = FetchStats()
        stats.record('Example.com', True, 12.0, 100)
        stats.record('example.COM', False, 30.0)
        snap = stats.snapshot()
        self.assertEqual(snap['requests'], 2)
        self.assertEqual(snap['failures'], 1)
        row = snap['hosts']['example.com']
        self.assertEqual(row['requests'], 2)
        self.assertEqual(row['avg_ms'], 21.0)
        self.assertEqual(row['last_ms'], 30.0)
        self.assertEqual(row['bytes_in'], 100)

    def test_host_cap_evicts_oldest_but_keeps_totals(self):
        stats = FetchStats(max_hosts=2)
        stats.record('a.host', True, 1.0)
        stats.record('b.host', True, 1.0)
        stats.record('c.host', True, 1.0)
        snap = stats.snapshot()
        self.assertEqual(len(snap['hosts']), 2)
        self.assertNotIn('a.host', snap['hosts'])
        self.assertEqual(snap['requests'], 3)

    def test_empty_host_ignored(self):
        stats = FetchStats()
        stats.record('', True, 1.0)
        stats.record(None, True, 1.0)
        self.assertEqual(stats.snapshot()['requests'], 0)


class _FakeResponse:
    def __init__(self, status, body=b'', headers=None):
        self.status = status
        self._body = body
        self._headers = headers or {}
        self.fp = SimpleNamespace(raw=SimpleNamespace(_sock=None))

    def getheader(self, name, default=None):
        return self._headers.get(name, default)

    def read(self, size=-1):
        return self._body


class _FakeConnection:
    script = []
    calls = 0

    def __init__(self, host, timeout=None):
        self.host = host

    def request(self, *args, **kwargs):
        pass

    def getresponse(self):
        type(self).calls += 1
        return type(self).script.pop(0)

    def close(self):
        pass


class FetcherWiringTests(unittest.TestCase):
    def setUp(self):
        original = politeness.PACER
        politeness.PACER = Pacer(min_interval=0, sleeper=lambda s: None)
        self.addCleanup(lambda: setattr(politeness, 'PACER', original))
        _FakeConnection.script = []
        _FakeConnection.calls = 0

    def test_web_access_retries_retryable_status_then_succeeds(self):
        _FakeConnection.script = [
            _FakeResponse(503, headers={'Retry-After': '0'}),
            _FakeResponse(200, b'hello')]
        with patch('web_access.resolve_public', return_value=['93.184.216.34']), \
                patch('web_access.HTTPSConnection', _FakeConnection):
            result = web_access.read_bytes('https://example.com/page')
        self.assertEqual(result['body'], b'hello')
        self.assertEqual(_FakeConnection.calls, 2)

    def test_web_access_does_not_retry_client_errors(self):
        _FakeConnection.script = [_FakeResponse(404)]
        with patch('web_access.resolve_public', return_value=['93.184.216.34']), \
                patch('web_access.HTTPSConnection', _FakeConnection):
            with self.assertRaisesRegex(ValueError, 'HTTP 404'):
                web_access.read_bytes('https://example.com/missing')
        self.assertEqual(_FakeConnection.calls, 1)

    def test_web_access_gives_up_after_bounded_retries(self):
        _FakeConnection.script = [_FakeResponse(503)] * 5
        with patch('web_access.resolve_public', return_value=['93.184.216.34']), \
                patch('web_access.HTTPSConnection', _FakeConnection):
            with self.assertRaisesRegex(ValueError, 'HTTP 503'):
                web_access.read_bytes('https://example.com/flaky')
        self.assertEqual(_FakeConnection.calls, 1 + web_access._MAX_RETRIES)

    def test_internet_lookup_records_telemetry(self):
        body = json.dumps({'ok': True}).encode()
        response = _FakeResponse(200, body, {'Content-Encoding': 'identity'})
        stats = FetchStats()
        conn = _FakeConnection('en.wikipedia.org')
        conn.getresponse = lambda: response
        with patch.object(politeness, 'STATS', stats), \
                patch('internet.HTTPSConnection', return_value=conn):
            result = internet.get_json('en.wikipedia.org', '/w/api.php')
        self.assertEqual(result, {'ok': True})
        row = stats.snapshot()['hosts']['en.wikipedia.org']
        self.assertEqual(row['requests'], 1)
        self.assertEqual(row['failures'], 0)
        self.assertEqual(row['bytes_in'], len(body))


if __name__ == '__main__':
    unittest.main()
