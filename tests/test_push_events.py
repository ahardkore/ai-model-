"""Tranche 4: SSE hub, revision watcher, and the push listener (#82)."""
import http.client
import json
from pathlib import Path
import queue
from tempfile import TemporaryDirectory
import threading
import time
import unittest

from push_events import Hub, RevisionWatcher, bare_host, file_signature, start_events_server


class HubTests(unittest.TestCase):
    def test_publish_fans_out_and_seeds_late_subscribers(self):
        hub = Hub()
        early = hub.subscribe()
        hub.publish({'revision': 1})
        self.assertEqual(early.get(timeout=1), {'revision': 1})
        late = hub.subscribe()
        self.assertEqual(late.get(timeout=1), {'revision': 1})  # seeded with last payload
        hub.publish({'revision': 2})
        self.assertEqual(early.get(timeout=1), {'revision': 2})
        self.assertEqual(late.get(timeout=1), {'revision': 2})

    def test_subscriber_cap_and_unsubscribe(self):
        hub = Hub(max_subscribers=1)
        first = hub.subscribe()
        self.assertIsNone(hub.subscribe())
        hub.unsubscribe(first)
        self.assertIsNotNone(hub.subscribe())
        self.assertEqual(hub.subscribers, 1)

    def test_full_queue_drops_instead_of_blocking(self):
        hub = Hub(queue_size=1)
        sub = hub.subscribe()
        hub.publish({'revision': 1})
        hub.publish({'revision': 2})  # queue full: dropped, publish must not block
        self.assertEqual(sub.get(timeout=1), {'revision': 1})
        with self.assertRaises(queue.Empty):
            sub.get(timeout=0.1)


class SignatureTests(unittest.TestCase):
    def test_file_signature_tracks_changes(self):
        with TemporaryDirectory() as temp:
            target = Path(temp) / 'state.json'
            self.assertEqual(file_signature([target]), ((0, 0),))
            target.write_text('one')
            first = file_signature([target])
            self.assertNotEqual(first, ((0, 0),))
            target.write_text('one-two')
            self.assertNotEqual(file_signature([target]), first)


class WatcherTests(unittest.TestCase):
    def test_publishes_only_on_change(self):
        hub = Hub()
        sub = hub.subscribe()
        state = {'value': 0}
        watcher = RevisionWatcher(hub, lambda: state['value'], interval=0.02)
        watcher.start()
        try:
            with self.assertRaises(queue.Empty):
                sub.get(timeout=0.15)  # no change, no publish
            state['value'] = 1
            self.assertEqual(sub.get(timeout=2), {'revision': 1})
            state['value'] = 2
            self.assertEqual(sub.get(timeout=2), {'revision': 2})
        finally:
            watcher.stop()
            watcher.join(timeout=2)
        self.assertFalse(watcher.is_alive())


class ListenerTests(unittest.TestCase):
    def setUp(self):
        self.hub = Hub()
        started = start_events_server(
            self.hub, lambda h: bare_host(h) == '127.0.0.1', '127.0.0.1',
            port=0, heartbeat=0.2)
        self.assertIsNotNone(started)
        self.server, self.thread = started
        self.port = self.server.server_address[1]
        self.addCleanup(self._stop)

    def _stop(self):
        self.server.shutdown()
        self.server.server_close()

    def _request(self, path, host=None, origin=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        headers = {'Host': host or f'127.0.0.1:{self.port}'}
        if origin:
            headers['Origin'] = origin
        conn.request('GET', path, headers=headers)
        return conn, conn.getresponse()

    @staticmethod
    def _read_until(response, needle, timeout=3.0):
        buffer = b''
        deadline = time.time() + timeout
        while time.time() < deadline:
            chunk = response.readline()
            if chunk:
                buffer += chunk
                if needle in buffer:
                    return buffer
            else:
                time.sleep(0.01)
        raise AssertionError('never saw %r; got %r' % (needle, buffer[:200]))

    def test_streams_connected_then_published_events(self):
        conn, response = self._request('/events', origin='http://127.0.0.1:8080')
        self.assertEqual(response.status, 200)
        self.assertEqual(response.getheader('Content-Type'), 'text/event-stream')
        self.assertEqual(response.getheader('Access-Control-Allow-Origin'), 'http://127.0.0.1:8080')
        self._read_until(response, b': connected')
        self.hub.publish({'revision': 5})
        data = self._read_until(response, b'"revision": 5')
        self.assertIn(b'data: {"revision": 5}', data)
        conn.close()

    def test_rejects_bad_host_and_wrong_origin_and_path(self):
        conn, response = self._request('/events', host='evil.example')
        response.read()
        self.assertEqual(response.status, 403)
        conn.close()
        conn, response = self._request('/events', origin='http://other.example:9999')
        response.read()
        self.assertEqual(response.status, 403)
        conn.close()
        conn, response = self._request('/nope')
        response.read()
        self.assertEqual(response.status, 404)
        conn.close()

    def test_full_hub_answers_503(self):
        full = Hub(max_subscribers=0)
        server, _thread = start_events_server(full, lambda h: True, '127.0.0.1', port=0)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        conn = http.client.HTTPConnection('127.0.0.1', server.server_address[1], timeout=5)
        conn.request('GET', '/events', headers={'Host': '127.0.0.1'})
        response = conn.getresponse()
        response.read()
        self.assertEqual(response.status, 503)
        conn.close()


if __name__ == '__main__':
    unittest.main()
