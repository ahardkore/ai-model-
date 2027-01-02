"""Prometheus text exposition (format 0.0.4) for the dashboard's /metrics route.

Standard library only. The format is written by hand: one `# HELP` and one
`# TYPE` line per family, then one sample per line. Label values escape
backslash, double quote and newline. The client library is a reference, not
a dependency, because Grove keeps its install lean.

Rules this module enforces, so a scrape is never silently wrong:

- A reading that is not known (None) produces no sample, and a family with no
  samples is left out entirely. A missing temperature sensor is absent, not 0.
- Counter names end in `_total`. Values are finite numbers, and a counter
  never goes down: the ask counters only grow.
- Sizes are in base units (bytes, seconds, celsius), as Prometheus expects.

`snapshot()` turns the readings the dashboard measured into families.
It does not measure anything itself, so it can be tested without a host.
"""
import math
import re
import threading

CONTENT_TYPE = 'text/plain; version=0.0.4; charset=utf-8'
MIB = 1024 * 1024
THERMAL_ZONE = '/sys/class/thermal/thermal_zone0/temp'

_NAME = re.compile(r'[a-zA-Z_:][a-zA-Z0-9_:]*\Z')
_LABEL = re.compile(r'[a-zA-Z_][a-zA-Z0-9_]*\Z')
_KINDS = ('gauge', 'counter')


class Family:
    """One metric family: its name, type, help text, and (labels, value) samples."""

    def __init__(self, name, kind, help_text, samples=()):
        self.name = name
        self.kind = kind
        self.help = help_text
        self.samples = list(samples)


def escape_label_value(value):
    return str(value).replace('\\', '\\\\').replace('\n', '\\n').replace('"', '\\"')


def escape_help(text):
    return str(text).replace('\\', '\\\\').replace('\n', '\\n')


def format_value(value):
    if isinstance(value, bool):
        return '1' if value else '0'
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError('metric values must be finite')
        return repr(value)
    raise ValueError('metric values must be numbers, not %s' % type(value).__name__)


def _check_family(family):
    if not isinstance(family.name, str) or not _NAME.match(family.name):
        raise ValueError('invalid metric name %r' % (family.name,))
    if family.kind not in _KINDS:
        raise ValueError('unknown metric type %r' % (family.kind,))
    if family.kind == 'counter' and not family.name.endswith('_total'):
        raise ValueError('counter %s must end in _total' % family.name)
    if not family.help:
        raise ValueError('metric %s needs help text' % family.name)


def render(families):
    """Return the exposition text for ``families``, or '' when nothing is known."""
    lines = []
    seen = set()
    for family in families:
        _check_family(family)
        if family.name in seen:
            raise ValueError('duplicate metric family %s' % family.name)
        seen.add(family.name)
        if not family.samples:
            continue
        lines.append('# HELP %s %s' % (family.name, escape_help(family.help)))
        lines.append('# TYPE %s %s' % (family.name, family.kind))
        for labels, value in family.samples:
            label_text = ''
            if labels:
                pairs = []
                for key in sorted(labels):
                    if not _LABEL.match(key) or key.startswith('__'):
                        raise ValueError('invalid label name %r' % (key,))
                    pairs.append('%s="%s"' % (key, escape_label_value(labels[key])))
                label_text = '{' + ','.join(pairs) + '}'
            lines.append('%s%s %s' % (family.name, label_text, format_value(value)))
    return '\n'.join(lines) + '\n' if lines else ''


class AskCounter:
    """Completed chat requests and their total wall time, safe across threads.

    Counters only grow, as Prometheus requires. They reset when the dashboard
    restarts, which the scraper sees as a counter reset, not as a decrease.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._count = 0
        self._seconds = 0.0

    def record(self, seconds):
        seconds = float(seconds)
        if not math.isfinite(seconds) or seconds < 0:
            raise ValueError('a request duration must be a finite, non-negative number')
        with self._lock:
            self._count += 1
            self._seconds += seconds

    def snapshot(self):
        with self._lock:
            return self._count, self._seconds


ASKS = AskCounter()


def _mib_to_bytes(value):
    return None if value is None else int(value * MIB)


def snapshot(readings):
    """Families for one scrape, from what the dashboard measured.

    Accepted keys (all optional; a missing or None key produces no sample):
    ``version`` (str), ``memory_total_mib``, ``memory_available_mib``,
    ``load_1m``, ``temperature_c``, ``model_resident`` (bool),
    ``server_rss_mib``, ``worker_rss_mib``, ``asks_total`` (int),
    ``ask_seconds_total`` (float), ``cluster_workers_configured`` (int).
    """
    r = readings or {}
    families = []

    def add(name, kind, help_text, samples):
        families.append(Family(name, kind, help_text,
                               [(labels, value) for labels, value in samples if value is not None]))

    version = r.get('version')
    add('grove_build_info', 'gauge', 'Grove version from the VERSION file (always 1).',
        [({'version': version}, 1)] if version else [])
    add('grove_memory_total_bytes', 'gauge', 'Total RAM the host reports.',
        [({}, _mib_to_bytes(r.get('memory_total_mib')))])
    add('grove_memory_available_bytes', 'gauge',
        'RAM the host reports as available, as a snapshot and not a reservation.',
        [({}, _mib_to_bytes(r.get('memory_available_mib')))])
    add('grove_load_average_1m', 'gauge', 'One-minute load average.',
        [({}, r.get('load_1m'))])
    add('grove_temperature_celsius', 'gauge',
        'SoC temperature from the thermal zone. Absent on hosts without a sensor.',
        [({}, r.get('temperature_c'))])
    resident = r.get('model_resident')
    add('grove_model_resident', 'gauge',
        '1 when a chat model is loaded in the dashboard process, otherwise 0.',
        [({}, None if resident is None else bool(resident))])
    add('grove_process_resident_memory_bytes', 'gauge',
        'Resident memory of the dashboard process and of its model worker process.',
        [({'process': 'dashboard'}, _mib_to_bytes(r.get('server_rss_mib'))),
         ({'process': 'model_worker'}, _mib_to_bytes(r.get('worker_rss_mib')))])
    add('grove_asks_total', 'counter',
        'Chat requests completed since the dashboard started.',
        [({}, r.get('asks_total'))])
    add('grove_ask_duration_seconds_total', 'counter',
        'Total wall time of completed chat requests since the dashboard started.',
        [({}, r.get('ask_seconds_total'))])
    add('grove_cluster_workers_configured', 'gauge',
        'Workers listed in the cluster inventory. Configured, not checked for reachability.',
        [({}, r.get('cluster_workers_configured'))])
    return families


def read_temperature(path=THERMAL_ZONE):
    """SoC temperature in celsius, or None when the sensor is missing or unreadable."""
    try:
        with open(path, encoding='ascii') as handle:
            raw = float(handle.read())
    except (OSError, ValueError):
        return None
    celsius = raw / 1000.0
    return round(celsius, 1) if math.isfinite(celsius) else None
