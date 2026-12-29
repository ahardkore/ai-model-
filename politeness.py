"""Shared fetch politeness for Grove's outbound HTTP (audit #89/#98).

One small engine used by every fetcher (internet lookup, public web reads,
quarantine downloads): per-host pacing so bursts stay polite, bounded
exponential backoff honoring ``Retry-After`` for retryable statuses, and
thread-safe per-host telemetry (requests, failures, latency, bytes) that
the dashboard surfaces in ``/status``. Defaults are deliberately modest
and configurable (``GROVE_FETCH_MIN_INTERVAL``); tests inject fake
clocks/sleepers via ``Pacer`` instances or patch the module pacer.
"""
import email.utils
import math
import os
import threading
import time
from datetime import datetime, timezone

DEFAULT_MIN_INTERVAL = 0.25
_MAX_RETRY_AFTER = 60.0
RETRYABLE_STATUSES = frozenset((408, 425, 429, 500, 502, 503, 504))


def _env_interval():
    raw = os.environ.get('GROVE_FETCH_MIN_INTERVAL')
    if raw is None:
        return DEFAULT_MIN_INTERVAL
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_MIN_INTERVAL
    return value if 0.0 <= value <= 5.0 else DEFAULT_MIN_INTERVAL


class Pacer:
    """Per-host request pacing with slot reservation (thread-safe)."""

    def __init__(self, min_interval=None, clock=time.monotonic, sleeper=time.sleep):
        self.min_interval = _env_interval() if min_interval is None else float(min_interval)
        self._clock = clock
        self._sleep = sleeper
        self._lock = threading.Lock()
        self._next_allowed = {}

    def wait(self, host):
        """Block until this host's next politeness slot; returns the delay used."""
        if not host:
            return 0.0
        key = str(host).lower()
        with self._lock:
            now = self._clock()
            slot = max(now, self._next_allowed.get(key, 0.0))
            self._next_allowed[key] = slot + self.min_interval
            if len(self._next_allowed) > 2048:
                cutoff = now - 300
                self._next_allowed = {name: when for name, when in self._next_allowed.items()
                                      if when > cutoff}
        delay = slot - now
        if delay > 0:
            self._sleep(delay)
        return delay

    def pause(self, seconds):
        """Sleep for a backoff delay through the injected sleeper."""
        if seconds and seconds > 0:
            self._sleep(float(seconds))


PACER = Pacer()


def backoff_seconds(attempt, retry_after=None, base=0.5, cap=8.0, rng=None):
    """Exponential backoff (attempt is 0-based), honoring Retry-After, bounded."""
    if retry_after is not None:
        try:
            seconds = float(retry_after)
        except (TypeError, ValueError):
            seconds = None
        if seconds is not None and math.isfinite(seconds):
            return max(0.0, min(seconds, _MAX_RETRY_AFTER))
    delay = min(cap, base * (2 ** max(0, int(attempt))))
    if rng is not None:
        delay *= 1.0 + rng.uniform(0.0, 0.25)
    return delay


def parse_retry_after(value, now=None):
    """Parse a Retry-After header (delta-seconds or HTTP-date) to seconds, or None."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return max(0.0, min(float(int(text)), 3600.0))
    except ValueError:
        pass
    try:
        moment = email.utils.parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    if moment is None:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    current = now or datetime.now(timezone.utc)
    return max(0.0, min((moment - current).total_seconds(), 3600.0))


def is_retryable_status(status):
    return status in RETRYABLE_STATUSES


class FetchStats:
    """Bounded thread-safe per-host accounting (requests/failures/latency/bytes)."""

    def __init__(self, max_hosts=64):
        self._max_hosts = max_hosts
        self._lock = threading.Lock()
        self._hosts = {}
        self._requests = 0
        self._failures = 0

    def record(self, host, ok, latency_ms, nbytes=0):
        if not host:
            return
        key = str(host).lower()[:253]
        with self._lock:
            row = self._hosts.get(key)
            if row is None:
                if len(self._hosts) >= self._max_hosts:
                    self._hosts.pop(next(iter(self._hosts)), None)
                row = self._hosts[key] = dict(requests=0, failures=0, bytes_in=0,
                                              latency_ms_total=0.0, samples=0, last_ms=0.0)
            row['requests'] += 1
            self._requests += 1
            if not ok:
                row['failures'] += 1
                self._failures += 1
            try:
                row['bytes_in'] += max(0, int(nbytes))
            except (TypeError, ValueError):
                pass
            ms = max(0.0, float(latency_ms)) if latency_ms is not None else 0.0
            row['latency_ms_total'] += ms
            row['samples'] += 1
            row['last_ms'] = round(ms, 1)

    def snapshot(self):
        with self._lock:
            hosts = {}
            for name, row in self._hosts.items():
                hosts[name] = dict(
                    requests=row['requests'], failures=row['failures'],
                    bytes_in=row['bytes_in'],
                    avg_ms=round(row['latency_ms_total'] / row['samples'], 1) if row['samples'] else 0.0,
                    last_ms=row['last_ms'])
            return dict(requests=self._requests, failures=self._failures, hosts=hosts)


STATS = FetchStats()


def record_fetch(host, ok, latency_ms, nbytes=0):
    STATS.record(host, ok, latency_ms, nbytes)


def snapshot():
    return STATS.snapshot()
