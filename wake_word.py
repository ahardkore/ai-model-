"""Opt-in hands-free wake word for Grove on a Pi 5 or a desktop.

Off by default. Grove never listens unless settings.json enables it, the
licence flag is set, and the model files exist on this machine. Nothing is
downloaded. The listener scores 80 ms frames with openWakeWord on ONNX Runtime
and keeps no audio: a frame is dropped as soon as it is scored. When the score
crosses the threshold, the listener releases the microphone and runs the same
five-second command recording the dashboard's microphone button uses.

The pre-trained openWakeWord wake-word models are CC BY-NC-SA 4.0 (non-commercial).
Grove ships none of them and does not check their terms. The owner chooses the
model and accepts its licence by setting wake_word.accept_licence. See
docs/WAKE_WORD.md.

Import-time cost is stdlib only. openWakeWord, NumPy and ONNX Runtime are
imported when the detector opens, and only on a host that enabled the feature.
The Pi Zero W profile never opens it. See requirements-wakeword.txt.
"""
import math
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

RATE = 16000
FRAME_SAMPLES = 1280          # 80 ms, the frame size openWakeWord predicts on
FRAME_BYTES = FRAME_SAMPLES * 2  # 16-bit mono PCM
# A trigger needs this many consecutive frames at or above the threshold, so a
# single-frame spike cannot fire the assistant. Two frames is 160 ms. Needs
# measurement with the real model; the onnx-wakeword reference uses three.
REQUIRED_FRAMES = 2


class FrameGate:
    """Fires once after REQUIRED_FRAMES consecutive scores at or above threshold.

    A below-threshold frame restarts the run. Firing restarts it too, so one
    spoken wake word cannot fire twice in a row.
    """

    def __init__(self, threshold, required=REQUIRED_FRAMES):
        self.threshold = threshold
        self.required = max(1, int(required))
        self.run = 0

    def update(self, score):
        if score >= self.threshold:
            self.run += 1
        else:
            self.run = 0
        if self.run >= self.required:
            self.run = 0
            return True
        return False

    def reset(self):
        self.run = 0
ROOT = Path(__file__).resolve().parent
PI_ZERO_REASON = 'The wake word is not available on the Pi Zero W profile.'

OFF = 'off'
LISTENING = 'listening'
COMMAND = 'command'
PAUSED = 'paused'
UNAVAILABLE = 'unavailable'
ERROR = 'error'
STATES = (OFF, LISTENING, COMMAND, PAUSED, UNAVAILABLE, ERROR)

DEFAULTS = dict(
    enabled=False,
    accept_licence=False,
    model=None,
    melspectrogram=None,
    embedding=None,
    threshold=0.5,
    cooldown_seconds=2.0,
    route_model='Local tools',
    profile='Default',
)


class WakeWordError(ValueError):
    """The wake word is disabled, misconfigured, or unavailable on this host."""


@dataclass(frozen=True)
class Config:
    enabled: bool
    accept_licence: bool
    model: Optional[Path]
    melspectrogram: Optional[Path]
    embedding: Optional[Path]
    threshold: float
    cooldown_seconds: float
    route_model: str
    profile: str


def _path(value, name, root):
    if not isinstance(value, str) or not value.strip():
        raise WakeWordError('Set wake_word.%s to the path of a local .onnx file.' % name)
    path = Path(value)
    if not path.is_absolute():
        path = root / path
    if path.suffix.lower() != '.onnx':
        raise WakeWordError('wake_word.%s must be an .onnx file (the tflite format is not supported).' % name)
    if not path.is_file():
        raise WakeWordError('wake_word.%s does not exist: %s' % (name, path.name))
    return path


def load_config(cfg, root=ROOT):
    """Validate the wake_word block of settings.json. Never downloads anything.

    A disabled block is accepted as written, so a stale or partial block cannot
    block startup. An enabled block must name local ONNX files and carry the
    licence acknowledgement, or it raises WakeWordError with the reason.
    """
    raw = cfg.get('wake_word') if isinstance(cfg, dict) else None
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise WakeWordError('wake_word must be an object in settings.json.')
    unknown = sorted(set(raw) - set(DEFAULTS))
    if unknown:
        raise WakeWordError('Unknown wake_word setting: ' + unknown[0])
    values = dict(DEFAULTS)
    values.update(raw)
    if not isinstance(values['enabled'], bool):
        raise WakeWordError('wake_word.enabled must be true or false.')
    if not values['enabled']:
        return Config(enabled=False, accept_licence=bool(values['accept_licence']), model=None,
                      melspectrogram=None, embedding=None, threshold=DEFAULTS['threshold'],
                      cooldown_seconds=DEFAULTS['cooldown_seconds'],
                      route_model=DEFAULTS['route_model'], profile=DEFAULTS['profile'])
    if values['accept_licence'] is not True:
        raise WakeWordError('Set wake_word.accept_licence to true after reading docs/WAKE_WORD.md. '
                            'The pre-trained wake-word models are CC BY-NC-SA 4.0 (non-commercial).')
    threshold = values['threshold']
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) \
            or not math.isfinite(threshold) or not 0 < threshold < 1:
        raise WakeWordError('wake_word.threshold must be a number above 0 and below 1.')
    cooldown = values['cooldown_seconds']
    if isinstance(cooldown, bool) or not isinstance(cooldown, (int, float)) \
            or not math.isfinite(cooldown) or not 0 <= cooldown <= 60:
        raise WakeWordError('wake_word.cooldown_seconds must be from 0 to 60.')
    for key in ('route_model', 'profile'):
        if not isinstance(values[key], str) or not values[key].strip():
            raise WakeWordError('wake_word.%s must be a name.' % key)
    if values['route_model'].strip() == 'Auto':
        # Auto routing needs a per-request routing id, which a wake-word answer does not have.
        raise WakeWordError("wake_word.route_model must name one model, not 'Auto'.")
    return Config(
        enabled=True,
        accept_licence=True,
        model=_path(values['model'], 'model', root),
        melspectrogram=_path(values['melspectrogram'], 'melspectrogram', root),
        embedding=_path(values['embedding'], 'embedding', root),
        threshold=float(threshold),
        cooldown_seconds=float(cooldown),
        route_model=values['route_model'].strip(),
        profile=values['profile'].strip(),
    )


class OpenWakeWordDetector:
    """Scores one 80 ms frame at a time. The heavy imports happen here, not at import time."""

    def __init__(self, config):
        import numpy
        from openwakeword.model import Model
        self._numpy = numpy
        self._model = Model(wakeword_models=[str(config.model)], inference_framework='onnx',
                            melspec_model_path=str(config.melspectrogram),
                            embedding_model_path=str(config.embedding))

    def score(self, frame):
        samples = self._numpy.frombuffer(frame, dtype=self._numpy.int16).copy()
        scores = self._model.predict(samples)
        return float(max(scores.values())) if scores else 0.0

    def close(self):
        pass


class ArecordSource:
    """Streams 16 kHz mono signed 16-bit PCM from arecord. Nothing is written to disk."""

    def __init__(self, command=None):
        self._process = subprocess.Popen(
            command or ['arecord', '-q', '-t', 'raw', '-f', 'S16_LE', '-c', '1', '-r', str(RATE)],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def read(self):
        return self._process.stdout.read1(4096)

    def close(self):
        process = self._process
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        if process.stdout and not process.stdout.closed:
            process.stdout.close()


def _short(error, limit=200):
    text = ' '.join(str(error).split()) or error.__class__.__name__
    return text[:limit]


class Listener:
    """Runs the frame loop on a daemon thread and reports its state.

    ``open_detector()`` returns an object with ``score(frame) -> float`` and
    ``close()``. ``open_source()`` returns an object with ``read() -> bytes``
    (b'' at end of stream) and ``close()``. ``on_trigger()`` runs one command
    with the microphone released and returns a dict that is kept as ``last``.
    """

    def __init__(self, config, *, on_trigger, open_detector=None, open_source=None,
                 clock=time.monotonic, wall_clock=time.time):
        self.config = config
        self._on_trigger = on_trigger
        self._open_detector = open_detector or (lambda: OpenWakeWordDetector(config))
        self._open_source = open_source or ArecordSource
        self._clock = clock
        self._wall_clock = wall_clock
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self._source = None
        self._paused = False
        self._cooldown_until = 0.0
        self.state = OFF
        self.reason = None
        self.triggers = 0
        self.last = None
        self.fatal = False

    def _set(self, state, reason=None):
        with self._lock:
            self.state = state
            self.reason = reason

    def _owns(self, source):
        """True while ``source`` is still the listener's open source (not closed on purpose)."""
        with self._lock:
            return self._source is source

    def _alive(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self):
        with self._lock:
            if self.fatal:
                raise WakeWordError(self.reason or 'The wake word is unavailable.')
            if not self.config.enabled:
                raise WakeWordError('The wake word is not enabled in settings.json.')
            if self._alive():
                return
            self._stop.clear()
            self.state, self.reason = OFF, None
            self._thread = threading.Thread(target=self._run, name='wake-word', daemon=True)
            self._thread.start()

    def pause(self):
        """Release the microphone and stop scoring until resume().

        Closing the source also unblocks a read that is waiting for audio.
        """
        with self._lock:
            self._paused = True
            if self.state == LISTENING:
                self.state = PAUSED
            source, self._source = self._source, None
        if source is not None:
            source.close()

    def resume(self):
        with self._lock:
            self._paused = False
        self.start()

    def stop(self, timeout=5):
        """Stop listening and release the microphone. A later start() listens again."""
        self._stop.set()
        with self._lock:
            self._paused = False
            source, self._source = self._source, None
        if source is not None:
            try:
                source.close()
            except Exception:
                pass
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout)

    def wait(self, timeout=5):
        """Block until the frame loop has exited (for tests and orderly shutdown)."""
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout)
        return thread is None or not thread.is_alive()

    def holds_microphone(self):
        """True only while an audio source is open, so the indicator can trust it."""
        with self._lock:
            return self._source is not None

    def status(self):
        with self._lock:
            return dict(
                enabled=self.config.enabled,
                state=self.state,
                reason=self.reason,
                model=self.config.model.name if self.config.model else None,
                threshold=self.config.threshold,
                triggers=self.triggers,
                last=dict(self.last) if self.last else None,
            )

    def _close_source(self):
        with self._lock:
            source, self._source = self._source, None
        if source is not None:
            source.close()

    def _command(self):
        self._set(COMMAND)
        try:
            result = self._on_trigger()
        except Exception as error:
            result = {'error': _short(error)}
        with self._lock:
            self.triggers += 1
            self.last = dict(result or {}, at=self._wall_clock())

    def _run(self):
        detector = None
        try:
            try:
                detector = self._open_detector()
            except Exception as error:
                raise WakeWordError('The wake-word model could not be loaded: ' + _short(error))
            while not self._stop.is_set():
                if self._paused:
                    self._close_source()
                    self._set(PAUSED)
                    self._stop.wait(0.2)
                    continue
                source = self._open_source()
                with self._lock:
                    if self._stop.is_set() or self._paused:
                        # stop() or pause() ran while the device was opening: do not keep it.
                        source.close()
                        continue
                    self._source = source
                self._set(LISTENING)
                pending = b''
                gate = FrameGate(self.config.threshold)  # a fresh run after every resume
                while not self._stop.is_set() and not self._paused:
                    try:
                        chunk = source.read()
                    except Exception:
                        if not self._owns(source):
                            break  # closed on purpose by pause(), stop() or a trigger
                        raise
                    if not chunk:
                        if not self._owns(source):
                            break  # closed on purpose; this is not a fault even if resume() ran since
                        raise WakeWordError('The microphone stopped delivering audio.')
                    pending += chunk
                    triggered = False
                    while len(pending) >= FRAME_BYTES and not triggered:
                        frame, pending = pending[:FRAME_BYTES], pending[FRAME_BYTES:]
                        score = detector.score(frame)
                        now = self._clock()
                        if gate.update(score) and now >= self._cooldown_until:
                            self._cooldown_until = now + self.config.cooldown_seconds
                            triggered = True
                    if triggered:
                        self._close_source()
                        self._command()
                        break
        except WakeWordError as error:
            self._set(ERROR, _short(error))
        except FileNotFoundError:
            self._set(ERROR, 'arecord is not installed, so the microphone cannot be opened.')
        except Exception as error:
            self._set(ERROR, 'The wake word stopped: ' + _short(error))
        finally:
            try:
                self._close_source()
            finally:
                if detector is not None:
                    detector.close()
                with self._lock:
                    if self.state not in (ERROR,):
                        self.state = OFF


def _disabled_config():
    return Config(False, False, None, None, None, DEFAULTS['threshold'],
                  DEFAULTS['cooldown_seconds'], DEFAULTS['route_model'], DEFAULTS['profile'])


def make_listener(cfg, *, on_trigger, unavailable=None, root=ROOT):
    """Build a listener from settings. Never raises and never opens the microphone.

    ``unavailable`` is a reason string for hosts where the feature cannot run at
    all (the Pi Zero W profile, shared preview). That is checked first, so such a
    host reports UNAVAILABLE even if the block is broken. A broken block on a
    supported host becomes ERROR with the reason. Both are fatal: start() refuses
    until the settings change and the dashboard restarts. A runtime microphone or
    model fault is not fatal and can be retried with resume().
    """
    if unavailable:
        listener = Listener(_disabled_config(), on_trigger=on_trigger)
        listener._set(UNAVAILABLE, str(unavailable))
        listener.fatal = True
        return listener
    try:
        config = load_config(cfg, root=root)
    except WakeWordError as error:
        listener = Listener(_disabled_config(), on_trigger=on_trigger)
        listener._set(ERROR, str(error))
        listener.fatal = True
        return listener
    return Listener(config, on_trigger=on_trigger)
