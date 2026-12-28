"""Native .grove inference for an enrolled worker (for example a Pi Zero W).

Standard library only, so it runs on a board without NumPy, Ollama or Docker.
It mirrors the local chat path in assistant.py: one resident decoder, the same
prompt layout, and the first line of the reply. Only the model tags the owner
enrolls are reachable, and each must be a .grove file inside the models folder.
"""
import os
from pathlib import Path
import re
import threading
import time

import pi_zero
from dialogue import prompt as chat_prompt
from worker import Worker, BINARY_NAME

TAG = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,120}')
DEFAULT_OUTPUT = 64
# The reply is only ever used up to its first line, and a 1 GHz ARMv6 core decodes
# slowly, so a native worker never generates more than this many characters.
MAX_OUTPUT = 256
# The coordinator gives a job 240 s in total; the decoder must answer (or fail) first,
# so a slow reply becomes a clear worker failure instead of an unknown job.
COORDINATOR_DEADLINE = 240
DECODER_TIMEOUT = COORDINATOR_DEADLINE - 40
PREFERRED = ('Grove-Lite-Q4-v0.4', 'Grove-Micro-v0.4', 'Grove-Nano-v0.4')


def decoder_problem():
    """Explain a missing native decoder at startup, rather than on the first job."""
    binary = Path(__file__).resolve().with_name(BINARY_NAME)
    if binary.is_file():
        return ''
    return ('The native decoder (' + BINARY_NAME + ') is not built beside cluster_worker.py. '
            'Run sh install-zero-w.sh on the Pi Zero W, then start the worker again.')


def available(directory):
    """Return the .grove tags in directory that the active profile allows."""
    tags = []
    for path in sorted(Path(directory).glob('*.grove')):
        try:
            size = path.stat().st_size
        except OSError:
            continue
        if pi_zero.model_allowed(path, size):
            tags.append(path.stem)
    return tags


def default_tag(tags):
    """Pick a sensible default: the best known small model that is present."""
    for name in PREFERRED:
        if name in tags:
            return name
    return tags[0] if tags else ''


def speed_verdict(seconds, characters=8):
    """Estimate a full-length reply from the on-board self-test.

    The self-test decodes a few characters; a full reply is MAX_OUTPUT characters.
    Returns (band, estimated_seconds). Bands: 'fast', 'slow' (fits the limit but
    takes a while), or 'too_slow' (would time out, so it is not useful as a worker).
    """
    full = max(0.0, seconds) / characters * MAX_OUTPUT
    if full <= DECODER_TIMEOUT / 2:
        return 'fast', full
    if full <= DECODER_TIMEOUT:
        return 'slow', full
    return 'too_slow', full


PROBE_QUESTION = 'What is a grove?'
PROBE_CHARACTERS = 64


def answers_well(reply):
    """A real answer: at least 12 letters in at least 3 words.

    This rejects empty, symbol-only and one-word noise (a model that produces nothing
    useful is not worth a worker). It cannot judge whether an answer is correct.
    """
    words = re.findall(r'[A-Za-z]+', reply or '')
    return len(words) >= 3 and sum(len(word) for word in words) >= 12


def probe(path, executable=None, characters=PROBE_CHARACTERS):
    """Ask one real question through the chat path. Returns (seconds, reply).

    Uses NativeInference, so the prompt, the reply trimming and the decoder are the
    ones a chat job uses. The time includes loading the model, which is conservative.
    """
    engine = NativeInference({'probe': path}, executable=executable)
    try:
        started = time.monotonic()
        reply = engine('probe', PROBE_QUESTION, '', [], max_tokens=characters)
        return time.monotonic() - started, reply
    finally:
        engine.close()


def choose_model(tags, directory, measure=None):
    """Pick the best model this board can answer in time, by measuring each candidate.

    Candidates are tried in preference order (PREFERRED first, then the rest). The first
    one that is not too slow wins. A candidate whose check fails is skipped. If none is
    usable, the fastest measured one is returned with band 'too_slow', so the owner can
    decide. A model whose reply is not a real answer (see answers_well) is skipped.
    Returns dict(tag, seconds, band, full, reply) or None when nothing could be measured.
    """
    measure = measure or probe
    ordered = [tag for tag in PREFERRED if tag in tags] + [tag for tag in tags if tag not in PREFERRED]
    measured = []
    for tag in ordered:
        try:
            seconds, reply = measure(Path(directory) / (tag + '.grove'))
        except Exception:
            continue
        if not answers_well(reply):
            continue
        band, full = speed_verdict(seconds, characters=PROBE_CHARACTERS)
        choice = dict(tag=tag, seconds=seconds, band=band, full=full, reply=reply)
        if band != 'too_slow':
            return choice
        measured.append(choice)
    if not measured:
        return None
    return min(measured, key=lambda choice: choice['full'])


def resolve(tags, directory):
    """Map owner-enrolled tags to model files. Refuse anything else."""
    found = {}
    for tag in tags:
        if not isinstance(tag, str) or not TAG.fullmatch(tag):
            raise ValueError('Native model tags are .grove file names without the extension')
        path = Path(directory) / (tag + '.grove')
        if not path.is_file():
            raise ValueError('Native model ' + tag + ' is not in the models folder; run install-zero-w.sh first')
        if not pi_zero.model_allowed(path, path.stat().st_size):
            raise ValueError('Native model ' + tag + ' is too large for this worker profile; choose a smaller one')
        found[tag] = path
    if not found:
        raise ValueError('Choose at least one native model tag')
    return found


def finish_reply(raw, count):
    """Turn raw decoder text into the reply the board's chat also shows.

    Only the first line is used, as in the local chat. If the decoder stopped on the
    budget (no line break and the full count was produced), the reply is cut back to its
    last complete sentence, so it never ends mid-word. A reply that ended on its own
    marker is returned unchanged.
    """
    if '\n' in raw or len(raw) < count:
        return raw.split('\n')[0]
    cut = max(raw.rfind('.'), raw.rfind('!'), raw.rfind('?'))
    if cut >= 0:
        return raw[:cut + 1]
    return raw


def self_test(path, executable=None, factory=Worker, characters=8):
    """Load one model and decode a few characters. Returns seconds taken.

    Run on the board before enrolment, so a broken decoder shows up at setup.
    """
    engine = factory(path, count=characters, executable=executable, timeout=DECODER_TIMEOUT)
    try:
        started = time.monotonic()
        engine.generate('User: hi\nPi: ', characters)
        return time.monotonic() - started
    finally:
        engine.close()


class NativeInference:
    """Callable with the same shape as ollama88.complete, backed by the decoder.

    One decoder is resident at a time. It is released after idle_seconds without a
    request (None keeps it loaded), so an idle board returns its RAM to the system.
    """

    max_output = MAX_OUTPUT

    def __init__(self, models, executable=None, factory=Worker, idle_seconds=None):
        self.models = dict(models)
        self.executable = executable
        self.factory = factory
        self.idle_seconds = idle_seconds
        self.lock = threading.Lock()
        self.engine = None
        self.key = None
        self._timer = None

    def _engine(self, tag, count):
        key = (tag, count)
        if self.engine is not None and self.key == key and not self.engine.closed:
            return self.engine
        self._drop()
        self.engine = self.factory(self.models[tag], count=count, executable=self.executable,
                                   timeout=DECODER_TIMEOUT)
        self.key = key
        return self.engine

    def _drop(self):
        if self.engine is not None:
            try:
                self.engine.close()
            finally:
                self.engine = None
                self.key = None

    def _arm(self):
        if self.idle_seconds is None:
            return
        if self._timer is not None:
            self._timer.cancel()
        self._timer = threading.Timer(self.idle_seconds, self._idle_release)
        self._timer.daemon = True
        self._timer.start()

    def _idle_release(self):
        # A request in progress holds the lock and re-arms the timer when it finishes.
        if not self.lock.acquire(blocking=False):
            return
        try:
            self._drop()
        finally:
            self.lock.release()

    def close(self):
        if self._timer is not None:
            self._timer.cancel()
        with self.lock:
            self._drop()

    def _prompt(self, engine, question, policy, recent):
        if engine.chat:
            return chat_prompt(question, recent, policy)
        history = ''.join('User: ' + q + '\nPi: ' + a + '\n' for q, a in reversed(recent))
        context = policy + '\n' + history
        if engine.byte:
            return context + 'User: ' + question + '\nPi: '
        known = set(engine.chars)
        prefix = ''.join(c for c in context + 'User: ' if c in known)
        return prefix + question + ''.join(c for c in '\nPi: ' if c in known)

    def __call__(self, tag, question, policy, recent, context=None, max_tokens=None):
        if tag not in self.models:
            raise ValueError('Model is not enabled by this worker owner')
        count = DEFAULT_OUTPUT if max_tokens is None else int(max_tokens)
        if not 1 <= count <= 4096:
            raise ValueError('Output budget must be between 1 and 4096 tokens')
        count = min(count, MAX_OUTPUT)
        with self.lock:
            try:
                engine = self._engine(tag, count)
                prompt = self._prompt(engine, question, policy, list(recent or []))
                answer = finish_reply(engine.generate(prompt, count)[len(prompt):], count)
            except Exception:
                # Any failure may leave the decoder stream unusable; reload next time.
                self._drop()
                raise
            finally:
                self._arm()
        return answer or '(empty completion)'
