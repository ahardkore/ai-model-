"""Native .grove inference for an enrolled worker (for example a Pi Zero W).

Standard library only, so it runs on a board without NumPy, Ollama or Docker.
It mirrors the local chat path in assistant.py: one resident decoder, the same
prompt layout, and the first line of the reply. Only the model tags the owner
enrolls are reachable, and each must be a .grove file inside the models folder.
"""
from pathlib import Path
import re
import threading

import pi_zero
from dialogue import prompt as chat_prompt
from worker import Worker, BINARY_NAME

TAG = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,120}')
DEFAULT_OUTPUT = 64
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


class NativeInference:
    """Callable with the same shape as ollama88.complete, backed by the decoder."""

    def __init__(self, models, executable=None, factory=Worker):
        self.models = dict(models)
        self.executable = executable
        self.factory = factory
        self.lock = threading.Lock()
        self.engine = None
        self.key = None

    def _engine(self, tag, count):
        key = (tag, count)
        if self.engine is not None and self.key == key and not self.engine.closed:
            return self.engine
        self._drop()
        self.engine = self.factory(self.models[tag], count=count, executable=self.executable,
                                   timeout=pi_zero.worker_timeout())
        self.key = key
        return self.engine

    def _drop(self):
        if self.engine is not None:
            try:
                self.engine.close()
            finally:
                self.engine = None
                self.key = None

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
        with self.lock:
            try:
                engine = self._engine(tag, count)
                prompt = self._prompt(engine, question, policy, list(recent or []))
                answer = engine.generate(prompt, count)[len(prompt):].split('\n')[0]
            except Exception:
                # Any failure may leave the decoder stream unusable; reload next time.
                self._drop()
                raise
        return answer or '(empty completion)'
