"""Install-time tok/s benchmarks, keyed by (model, host fingerprint).

Right after a model is installed/registered, Grove times a tiny fixed
generation against the local runtime and stores tokens/sec under
``grove-data/model-benchmarks.json``. Numbers are only meaningful for
the host that produced them, so lookups require an exact host-key
match (machine + CPU count + memory bucket). Benchmarking is advisory
and fail-silent: ``GROVE_MODEL_BENCHMARK=off`` disables it, and any
runtime error simply records nothing. Local GGUF files and cluster
locations are not benchmarked — there is no running server to time on
this host (a worker's speed belongs to the worker).
"""
import json
import os
import platform
import statistics
import tempfile
import threading
import time
from datetime import datetime, timezone
from http.client import HTTPConnection, HTTPException
from pathlib import Path

PROMPT = 'Write a haiku about a small single-board computer.'
TOKENS = 32
# Measured generations per install. The median of each split metric is stored,
# so one slow or fast run does not set the figure shown to the user.
RUNS = 3
_MAX_FILE = 256 * 1024
_MAX_RESPONSE = 1024 * 1024


def host_key():
    """Coarse host fingerprint: 'aarch64-4cpu-8g' style."""
    machine = (platform.machine() or 'unknown').lower() or 'unknown'
    cpus = os.cpu_count() or 0
    mem_gib = 0
    try:
        for line in Path('/proc/meminfo').read_text().splitlines():
            if line.startswith('MemTotal:'):
                mem_gib = round(int(line.split()[1]) / 1048576)
                break
    except (OSError, ValueError, IndexError):
        pass
    return '%s-%dcpu-%dg' % (machine.replace('_', ''), cpus, mem_gib)


def _path(root):
    return Path(root) / 'grove-data' / 'model-benchmarks.json'


def load(root):
    """All recorded benchmarks {model: {host: entry}}; {} on any problem."""
    try:
        path = _path(root)
        if path.stat().st_size > _MAX_FILE:
            return {}
        data = json.loads(path.read_text(encoding='utf8'))
    except (OSError, ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def lookup(root, model, host=None):
    """Entry for this host only; numbers from other hosts are meaningless."""
    entries = load(root).get(model)
    if not isinstance(entries, dict):
        return None
    entry = entries.get(host or host_key())
    return entry if isinstance(entry, dict) else None


def count(root, host=None):
    """How many (model, host) entries exist for this host."""
    wanted = host or host_key()
    return sum(1 for entries in load(root).values()
               if isinstance(entries, dict) and wanted in entries)


def _save(root, data):
    path = _path(root)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.benchmarks-')
    try:
        with os.fdopen(fd, 'w', encoding='utf8') as output:
            json.dump(data, output)
        os.replace(tmp, path)
        path.chmod(0o600)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _ollama_unload(tag):
    """Ask Ollama to drop the model, so the next request is a cold load. Best effort."""
    try:
        conn = HTTPConnection('127.0.0.1', 11434, timeout=60)
        try:
            conn.request('POST', '/api/generate', json.dumps({'model': tag, 'keep_alive': 0}),
                         {'Content-Type': 'application/json'})
            conn.getresponse().read(_MAX_RESPONSE)
        finally:
            conn.close()
        return True
    except (OSError, ValueError, HTTPException):
        return False


def _ollama_resident(tag):
    """Bytes the loaded model occupies, from Ollama's /api/ps; None if not listed."""
    conn = HTTPConnection('127.0.0.1', 11434, timeout=10)
    try:
        conn.request('GET', '/api/ps')
        response = conn.getresponse()
        raw = response.read(_MAX_RESPONSE + 1)
        if response.status != 200 or len(raw) > _MAX_RESPONSE:
            return None
        models = json.loads(raw).get('models') or []
    finally:
        conn.close()
    for entry in models:
        if isinstance(entry, dict) and tag in (entry.get('model'), entry.get('name')):
            size = entry.get('size')
            return size if type(size) is int and size > 0 else None
    return None


def _mem_read():
    """(MemTotal, MemAvailable) in KiB from /proc/meminfo, or None off Linux."""
    try:
        fields = {}
        for line in Path('/proc/meminfo').read_text().splitlines():
            name, _, rest = line.partition(':')
            if name in ('MemTotal', 'MemAvailable'):
                fields[name] = int(rest.split()[0])
        return (fields['MemTotal'], fields['MemAvailable'])
    except (OSError, ValueError, IndexError, KeyError):
        return None


class _MemorySampler:
    """Tracks system memory in use while a benchmark runs.

    A thread samples MemAvailable every ``interval`` seconds, and a final read
    happens on exit. The figures are system-wide, so they include the OS and
    other processes. Page cache can hide some of the model's pages, so treat
    ``peak_used_mib`` as a lower bound for the model's cost. Off Linux every
    field is None.
    """

    def __init__(self, interval=0.1):
        self.interval = interval
        self.total = self.baseline = self.lowest = None
        self._stop = threading.Event()
        self._thread = None

    def _observe(self):
        reading = _mem_read()
        if reading and (self.lowest is None or reading[1] < self.lowest):
            self.lowest = reading[1]

    def __enter__(self):
        reading = _mem_read()
        if reading:
            self.total, self.baseline = reading
            self.lowest = reading[1]
            self._thread = threading.Thread(target=self._sample, daemon=True)
            self._thread.start()
        return self

    def _sample(self):
        while not self._stop.wait(self.interval):
            self._observe()

    def __exit__(self, *exc):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
        self._observe()
        return False

    def summary(self):
        if self.total is None:
            return dict(mem_total_mib=None, baseline_used_mib=None, peak_used_mib=None)
        return dict(mem_total_mib=round(self.total / 1024),
                    baseline_used_mib=round((self.total - self.baseline) / 1024),
                    peak_used_mib=round((self.total - self.lowest) / 1024))


def _ollama(tag, cold=False):
    """One generation. Returns prompt-processing and generation timings separately.

    Ollama reports both phases itself (prompt_eval_* and eval_*), so neither
    includes model loading or the HTTP round trip. ``cold`` first unloads the
    model, so this request's ``load_duration`` is a cold-start figure.
    """
    if cold:
        _ollama_unload(tag)
    conn = HTTPConnection('127.0.0.1', 11434, timeout=300)
    started = time.monotonic()
    try:
        conn.request('POST', '/api/generate', json.dumps({
            'model': tag, 'prompt': PROMPT, 'stream': False,
            'options': {'num_predict': TOKENS, 'temperature': 0}}),
            {'Content-Type': 'application/json'})
        response = conn.getresponse()
        raw = response.read(_MAX_RESPONSE + 1)
        if response.status != 200 or len(raw) > _MAX_RESPONSE:
            raise ValueError('benchmark request failed (HTTP %s)' % response.status)
        data = json.loads(raw)
    finally:
        conn.close()
    wall = time.monotonic() - started
    tokens = data.get('eval_count')
    if not (type(tokens) is int and tokens > 0):
        raise ValueError('benchmark response carried no generation count')
    nanos = data.get('eval_duration')
    gen_seconds = nanos / 1e9 if type(nanos) is int and nanos > 0 else wall
    prompt_tokens = data.get('prompt_eval_count')
    prompt_nanos = data.get('prompt_eval_duration')
    if type(prompt_tokens) is int and prompt_tokens > 0 and type(prompt_nanos) is int and prompt_nanos > 0:
        prefill = (prompt_tokens, prompt_nanos / 1e9)
    else:
        prefill = None
    load_nanos = data.get('load_duration')
    load_seconds = load_nanos / 1e9 if type(load_nanos) is int and load_nanos > 0 else None
    return dict(tokens=tokens, gen_seconds=gen_seconds, prefill=prefill, split=True, source='ollama',
                load_seconds=load_seconds)


def _lamq(remainder):
    import lamq88
    base, model = lamq88.parse_location(remainder)
    if not model:
        raise ValueError('no LAMQ model named for benchmarking')
    conn = lamq88._connect(base, timeout=60)
    started = time.monotonic()
    try:
        conn.request('POST', '/v1/chat/completions', json.dumps({
            'model': model, 'messages': [{'role': 'user', 'content': PROMPT}],
            'max_tokens': TOKENS, 'temperature': 0, 'stream': False}),
            lamq88._headers())
        response = conn.getresponse()
        raw = response.read(_MAX_RESPONSE + 1)
        if response.status != 200 or len(raw) > _MAX_RESPONSE:
            raise ValueError('benchmark request failed (HTTP %s)' % response.status)
        data = json.loads(raw)
    finally:
        conn.close()
    tokens = (data.get('usage') or {}).get('completion_tokens')
    if type(tokens) is int and tokens > 0:
        # No timing split from this runtime: the rate includes prompt processing.
        return dict(tokens=tokens, gen_seconds=time.monotonic() - started, prefill=None,
                    split=False, source='lamq', load_seconds=None)
    raise ValueError('benchmark response carried no usage count')


def _rate(tokens, seconds):
    return tokens / seconds if seconds > 0 else 0.0


def benchmark(location, runs=RUNS):
    """Time RUNS tiny generations for an ollama:/lamq: location.

    Prompt processing and generation are reported as separate medians, since
    they are limited by different things (prompt processing by compute over the
    input, generation by memory bandwidth). ``tok_s`` repeats the generation
    median for callers that read the older field.

    Also recorded: ``load_seconds`` (cold load, Ollama only, from the first run),
    ``model_mib`` (resident size reported by Ollama), and the system memory
    sampled during the runs (``baseline_used_mib``, ``peak_used_mib``,
    ``mem_total_mib``; see ``_MemorySampler``). Any field the runtime does not
    report is None.
    """
    if not isinstance(location, str):
        raise ValueError('unsupported model location')
    model_mib = None
    if location.startswith('ollama:'):
        tag = location[len('ollama:'):]
        # Only the first run is cold: it unloads the model, so its load time is measured.
        measure = lambda index: _ollama(tag, cold=index == 0)
    elif location.startswith('lamq:'):
        measure = lambda index: _lamq(location[len('lamq:'):])
    else:
        raise ValueError('only local Ollama/LAMQ runtimes can be benchmarked here')
    with _MemorySampler() as sampler:
        runs = [measure(index) for index in range(max(1, int(runs)))]
        if location.startswith('ollama:'):
            try:
                size = _ollama_resident(tag)
            except Exception:
                size = None
            model_mib = round(size / 1048576) if size else None
    gen_samples = [round(_rate(run['tokens'], run['gen_seconds']), 2) for run in runs]
    gen_rate = round(statistics.median(gen_samples), 2)
    prefill_samples = [round(_rate(*run['prefill']), 2) for run in runs if run['prefill']]
    prefill_rate = round(statistics.median(prefill_samples), 2) if prefill_samples else None
    split = all(run['split'] for run in runs)
    return dict(tokens=runs[0]['tokens'],
                seconds=round(statistics.median(run['gen_seconds'] for run in runs), 3),
                tok_s=gen_rate,
                gen_tok_s=gen_rate,
                prefill_tok_s=prefill_rate,
                gen_includes_prefill=not split,
                samples=gen_samples,
                prefill_samples=prefill_samples,
                runs=len(runs),
                load_seconds=runs[0].get('load_seconds'),
                model_mib=model_mib,
                **sampler.summary(),
                source=runs[0]['source'], host=host_key(),
                at=datetime.now(timezone.utc).isoformat(timespec='seconds'))


def record(root, model, location):
    """Benchmark and persist; return the entry or None. Never raises."""
    if os.environ.get('GROVE_MODEL_BENCHMARK') == 'off':
        return None
    try:
        entry = benchmark(location)
        data = load(root)
        entries = data.get(model)
        if not isinstance(entries, dict):
            entries = {}
        entries[entry['host']] = entry
        data[model] = entries
        _save(root, data)
        return entry
    except Exception:
        return None
