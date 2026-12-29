"""Server-sent push notifications for the dashboard (foundation audit #82).

A tiny dedicated listener streams revision events to browsers so job
polling can wake instantly instead of every 2 seconds. It runs on its own
port (default 8081, ``GROVE_EVENTS_PORT``) because the main server's
handler slots are a bounded budget for request/response work and a
long-lived stream must never squat one. If the port is unusable (or a
deployment maps only the main port), the UI silently keeps its polling
fallback. Payloads carry only a monotonic revision counter — clients
re-fetch real state through the existing API — so this channel needs no
secrets and adds no new trust: the same Host allowlist as the main server
applies, port-insensitively.
"""
import json
import os
import queue
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

DEFAULT_PORT = 8081
_HEARTBEAT_SECONDS = 15.0


def events_port():
    raw = os.environ.get('GROVE_EVENTS_PORT')
    try:
        port = int(raw) if raw is not None else DEFAULT_PORT
    except (TypeError, ValueError):
        return DEFAULT_PORT
    return port if 0 <= port <= 65535 else DEFAULT_PORT


def bare_host(value):
    """Host header without port (``name:8081``/``[::1]:8081`` -> ``name``/``[::1]``)."""
    value = str(value or '').strip().lower()
    if value.startswith('['):
        return value.split(']', 1)[0] + ']' if ']' in value else value
    if value.count(':') == 1:
        return value.rsplit(':', 1)[0]
    return value


class Hub:
    """Bounded fan-out of revision payloads to SSE subscribers."""

    def __init__(self, max_subscribers=8, queue_size=16):
        self._max = max_subscribers
        self._queue_size = queue_size
        self._lock = threading.Lock()
        self._subs = set()
        self._last = None

    def subscribe(self):
        """Return a new subscriber queue (seeded with the last payload), or None if full."""
        with self._lock:
            if len(self._subs) >= self._max:
                return None
            subscriber = queue.Queue(maxsize=self._queue_size)
            self._subs.add(subscriber)
            last = self._last
        if last is not None:
            subscriber.put_nowait(last)
        return subscriber

    def unsubscribe(self, subscriber):
        with self._lock:
            self._subs.discard(subscriber)

    def publish(self, payload):
        """Remember and fan out a payload; full queues simply coalesce (drop)."""
        with self._lock:
            self._last = payload
            subscribers = list(self._subs)
        for subscriber in subscribers:
            try:
                subscriber.put_nowait(payload)
            except queue.Full:
                pass

    @property
    def subscribers(self):
        with self._lock:
            return len(self._subs)


def file_signature(paths):
    """Cheap change signature over files: (mtime_ns, size) each, zeros when absent."""
    parts = []
    for path in paths:
        try:
            stat_result = path.stat()
            parts.append((stat_result.st_mtime_ns, stat_result.st_size))
        except OSError:
            parts.append((0, 0))
    return tuple(parts)


class RevisionWatcher(threading.Thread):
    """Poll a cheap signature; publish a monotonic revision whenever it changes."""

    def __init__(self, hub, signature_fn, interval=1.0):
        super().__init__(daemon=True, name='grove-push-watcher')
        self._hub = hub
        self._fn = signature_fn
        self._interval = interval
        self._halt = threading.Event()  # not _stop: that name is Thread's own
        self._counter = 0

    def stop(self):
        self._halt.set()

    def _signature(self):
        try:
            return self._fn()
        except Exception:
            return None

    def run(self):
        signature = self._signature()
        while not self._halt.wait(self._interval):
            current = self._signature()
            if current != signature:
                signature = current
                self._counter += 1
                self._hub.publish({'revision': self._counter})


def make_handler(hub, host_allowed, heartbeat=_HEARTBEAT_SECONDS):
    class EventsHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if urlsplit(self.path).path != '/events':
                self.send_error(404)
                return
            hosts = self.headers.get_all('Host') or []
            if len(hosts) > 1 or not host_allowed(hosts[0] if hosts else ''):
                self.send_error(403)
                return
            origin = self.headers.get('Origin')
            allow_origin = None
            if origin:
                parsed = urlsplit(origin)
                if parsed.scheme not in ('http', 'https') \
                        or bare_host(parsed.netloc) != bare_host(hosts[0]):
                    self.send_error(403)
                    return
                allow_origin = '%s://%s' % (parsed.scheme, parsed.netloc)
            subscriber = hub.subscribe()
            if subscriber is None:
                self.send_response(503)
                self.send_header('Retry-After', '5')
                self.end_headers()
                return
            try:
                self.send_response(200)
                self.send_header('Content-Type', 'text/event-stream')
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Connection', 'keep-alive')
                self.send_header('X-Accel-Buffering', 'no')
                if allow_origin:
                    self.send_header('Access-Control-Allow-Origin', allow_origin)
                    self.send_header('Vary', 'Origin')
                self.end_headers()
                self.wfile.write(b': connected\n\n')
                self.wfile.flush()
                while True:
                    try:
                        payload = subscriber.get(timeout=heartbeat)
                        self.wfile.write(('data: ' + json.dumps(payload) + '\n\n').encode('utf-8'))
                    except queue.Empty:
                        self.wfile.write(b': ping\n\n')
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                hub.unsubscribe(subscriber)

    return EventsHandler


def start_events_server(hub, host_allowed, bind_host, port=None, heartbeat=_HEARTBEAT_SECONDS):
    """Start the push listener; return (server, thread) or None when unavailable."""
    handler = make_handler(hub, host_allowed, heartbeat)
    try:
        server = ThreadingHTTPServer((bind_host, events_port() if port is None else port), handler)
    except OSError:
        return None
    thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.25},
                              daemon=True, name='grove-push-events')
    thread.start()
    return server, thread
