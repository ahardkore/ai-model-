"""Raspberry Pi Zero W profile: detection and conservative limits.

The Pi Zero W (BCM2835, ARM1176JZF-S, ARMv6, 1 GHz, single core, 512 MB
RAM shared with the GPU) is a 32-bit-only board. The full Grove install
assumes 64-bit ARM/x86, several pip packages with no ARMv6 wheels, and
enough RAM for training, a browser, OCR, GGUF/Ollama chat models and
background autonomy jobs. None of that fits on a Zero W.

This module is stdlib-only (it must import before NumPy, which the Zero W
build does not install at all) and provides:

- ``parse_board`` / ``board_name`` / ``is_zero_w``: strict detection from
  the device-tree model string. A 512 MB RAM reading alone never enables
  the profile, so containers and small non-Pi hosts are unaffected.
- ``enabled``: true when ``GROVE_PROFILE`` is one of ``zero``/``zero-w``/
  ``pi-zero-w`` or the board is a Pi Zero W; ``GROVE_PROFILE=off`` (or
  ``default``) opts out. The explicit override exists for testing and for
  non-Pi 512 MB boards that want the same limits.
- ``configure``: idempotently sets conservative environment defaults
  (single thread, idle model release, no speech cache). Operator values
  already in the environment are respected.
- ``profile`` / ``model_allowed`` / ``check_model``: the inference-only
  limits enforced by the dashboard/assistant/worker on this profile.

Pi Zero 2 W is a different board (Cortex-A53, quad-core, 64-bit capable)
and is deliberately *not* matched here; use the normal 64-bit install
for it. See docs/PI_ZERO_W.md.
"""
import os
import platform
from functools import lru_cache
from pathlib import Path

PROFILE_ENV = 'GROVE_PROFILE'
TEMPERATURE_FILE = '/sys/class/thermal/thermal_zone0/temp'
ZERO_VALUE = 'zero'
ZERO_ALIASES = ('zero', 'zero-w', 'zero_w', 'pi-zero-w')

# Native .grove models are mmap'd, so file size is not RAM, but CPU time
# per token grows with model size and the ARM1176 has no NEON. 1 MiB keeps
# Nano/Micro/Lite/Lite-Q4/Pocket/Reader/Facts/Distilled and excludes
# Standard/Plus/Manuals. .npz needs NumPy (not installed on Zero W) and
# .gguf needs llama.cpp with a 1024+ token context; both are excluded.
MAX_MODEL_BYTES = 1024 * 1024
ALLOWED_SUFFIXES = ('.grove',)

# Environment defaults applied by configure() when not already set.
ENV_DEFAULTS = {
    'GROVE_PROFILE': ZERO_VALUE,
    'GROVE_INFERENCE_THREADS': '1',
    'OPENBLAS_NUM_THREADS': '1',
    'OMP_NUM_THREADS': '1',
    'MKL_NUM_THREADS': '1',
    'NUMEXPR_NUM_THREADS': '1',
    # Release the resident model after a minute idle so the OS can reclaim
    # RAM; the next request reloads it (mmap'd, so reload is cheap).
    'GROVE_MODEL_IDLE_SECONDS': '60',
    # Do not retain the Vosk model between microphone requests.
    'GROVE_SPEECH_CACHE': '0',
}


def parse_board(text):
    """Map a device-tree model string to a board id, or None.

    Pure function so it can be tested without Pi hardware. Matching is
    case-insensitive and requires the full "zero w" / "zero 2 w" token so
    that "Pi Zero" (v1.3, no wireless) and "Pi Zero 2 W" are not confused
    with the original Zero W.
    """
    if not text or not isinstance(text, str):
        return None
    name = ' '.join(text.replace('\x00', ' ').split()).lower()
    if 'zero 2 w' in name:
        return 'zero-2-w'
    if 'zero w' in name:
        return 'zero-w'
    if 'raspberry pi' in name:
        return 'pi'
    return None


@lru_cache(maxsize=1)
def board_name():
    """Best-effort board string from device-tree / cpuinfo, else None.

    Cached: the device tree cannot change while the process runs, and this is
    consulted on every request by enabled(). Tests patch it, not the files.
    """
    for path in ('/proc/device-tree/model',
                 '/sys/firmware/devicetree/base/model'):
        try:
            value = Path(path).read_text().strip('\x00\n ')
            if value:
                return value
        except OSError:
            continue
    try:
        for line in Path('/proc/cpuinfo').read_text().splitlines():
            if line.startswith('Model'):
                value = line.split(':', 1)[-1].strip()
                if value:
                    return value
    except OSError:
        pass
    return None


def is_zero_w(board=None, arch=None):
    """True only for the original Pi Zero W (not Zero 2 W, not Pi 4/5)."""
    if board is None:
        board = board_name()
    if parse_board(board) != 'zero-w':
        return False
    # The Zero W CPU is 32-bit ARMv6; a 64-bit kernel cannot be running
    # on it. Accept armv6l/armv7l (32-bit OS) and unknown arch strings
    # from containers that still report the board, but reject aarch64.
    machine = arch if arch is not None else platform.machine()
    return machine != 'aarch64'


def board_temperature(path=TEMPERATURE_FILE):
    """SoC temperature in degrees Celsius, or None where the board does not report it."""
    try:
        value = int(Path(path).read_text().strip()) / 1000
    except (OSError, ValueError):
        return None
    return round(value, 1) if -40 <= value <= 125 else None


def enabled():
    """True when the Zero W profile is active (explicit or detected)."""
    value = os.environ.get(PROFILE_ENV, '').strip().lower()
    if value == 'default' or value == 'off' or value == '0':
        return False  # Explicit opt-out for a board that would otherwise match.
    if value in ZERO_ALIASES:
        return True
    return is_zero_w()


def configure():
    """Apply conservative env defaults if the profile is active.

    Returns the profile dict (see profile()). Safe to call repeatedly and
    before importing NumPy or launching the native binary. Never overrides
    an operator-provided value.
    """
    if enabled():
        for key, value in ENV_DEFAULTS.items():
            os.environ.setdefault(key, value)
    return profile()


def profile():
    """Describe the active profile and its limits (JSON-serialisable)."""
    board = board_name()
    active = enabled()
    return {
        'name': ZERO_VALUE if active else 'default',
        'enabled': active,
        'board': board,
        'board_id': parse_board(board),
        'architecture': platform.machine(),
        'inference_only': active,
        'training_enabled': not active,
        'browser_enabled': not active,
        'ocr_enabled': not active,
        'gguf_enabled': not active,
        'ollama_enabled': not active,
        'numpy_models_enabled': not active,
        'idle_autonomy_enabled': not active,
        'max_model_bytes': MAX_MODEL_BYTES if active else None,
        'allowed_model_suffixes': list(ALLOWED_SUFFIXES) if active else None,
        'inference_threads': 1 if active else None,
        # Deliberately NOT lowered: a browser opens ~6 parallel connections for
        # the dashboard's CSS/JS, and a smaller ceiling makes the server drop
        # those requests (measured: 2 slots lost 5-6 of 9 asset loads), which
        # leaves the page half loaded. Each idle handler thread is tiny; the
        # RAM budget is enforced per model, not per connection.
        'http_slots': 8,
        'model_idle_seconds': 60 if active else None,
    }


def model_idle_seconds(default=60):
    """Seconds before an idle resident decoder is released (the Zero W default is 60)."""
    try:
        value = int(os.environ.get('GROVE_MODEL_IDLE_SECONDS', default if enabled() else 0))
    except ValueError:
        return default
    return value if value > 0 else None


def worker_timeout(default=120):
    """Seconds allowed for one native response.

    The desktop default assumes a fast core. A long prompt plus 64 tokens can
    take minutes on ARMv6, and a timeout would kill a perfectly healthy worker
    in the middle of an answer, so the profile allows more by default. Anyone
    can pin it with GROVE_WORKER_TIMEOUT.
    """
    fallback = 300 if enabled() else default
    try:
        value = int(os.environ.get('GROVE_WORKER_TIMEOUT', fallback))
    except ValueError:
        return default
    return value if 5 <= value <= 3600 else default


def model_allowed(path, size=None):
    """True if a model file may load under the Zero W profile.

    When the profile is inactive every model is allowed. When active,
    only small native .grove files are allowed; size is checked when
    known, otherwise the caller should use check_model() which stats
    the file.
    """
    if not enabled():
        return True
    name = str(path).lower()
    if not name.endswith(ALLOWED_SUFFIXES):
        return False
    if size is not None and size > MAX_MODEL_BYTES:
        return False
    return True


def check_model(path):
    """Raise ValueError with a helpful message if the model is not allowed.

    Returns the file size in bytes when allowed. Missing files raise the
    normal OSError from stat(), so callers keep their existing error
    handling for absent models.
    """
    if not enabled():
        return None
    name = str(path)
    lower = name.lower()
    if lower.endswith('.gguf'):
        raise ValueError(
            'GGUF models are disabled on the Pi Zero W profile: they need '
            'llama.cpp and a 1024+ token context that does not fit in '
            '512 MB. Use a small native .grove model (Nano/Micro/Lite-Q4).')
    if lower.startswith('ollama:'):
        raise ValueError(
            'Ollama models are disabled on the Pi Zero W profile: the '
            'managed Ollama runtime has no ARMv6 build and a chat model '
            'does not fit in 512 MB. Use a small native .grove model.')
    if lower.endswith('.npz'):
        raise ValueError(
            'NumPy (.npz) models are disabled on the Pi Zero W profile: '
            'NumPy is not installed in the stdlib-only Zero W build and '
            'loading weights into RAM is too heavy for 512 MB. Use a '
            'small native .grove model (Nano/Micro/Lite-Q4).')
    if not lower.endswith(ALLOWED_SUFFIXES):
        raise ValueError(
            'Only small native .grove models are allowed on the Pi Zero W '
            f'profile (at most {MAX_MODEL_BYTES // 1024} KiB): {name}')
    try:
        size = Path(name).stat().st_size
    except ValueError as error:  # e.g. a NUL byte from a hand-edited settings file
        raise ValueError('The configured model path is not a usable file path.') from error
    if size > MAX_MODEL_BYTES:
        raise ValueError(
            f'Model is {size} bytes, over the Pi Zero W limit of '
            f'{MAX_MODEL_BYTES} bytes. Use Nano, Micro or Lite-Q4 '
            '(see models/Grove-Nano-v0.4.grove).')
    return size


# Actions that need a backend the Zero W profile does not provide. Each maps
# to the reason shown to the operator, so the dashboard answers clearly
# instead of importing a package that is not installed or exhausting RAM.
_TRAINING = 'NumPy training and several hundred MB of RAM'
_CHAT = 'a GGUF or Ollama chat model, which has no ARMv6 runtime'
_BROWSER = 'the bundled Chromium browser'
_AUTONOMY = 'background autonomy jobs, which would compete with chat for the only CPU core'
BLOCKED_ACTIONS = {
    'train': _TRAINING,
    'stop': _TRAINING,
    'resume': _TRAINING,
    'evaluate': 'NumPy model evaluation',
    'compare': 'NumPy model comparison',
    'embedLibrary': 'NumPy library embeddings',
    'index': 'NumPy document indexing',
    'setupChatModel': _CHAT,
    'chatModelJob': _CHAT,
    'cancelChatModelJob': _CHAT,
    'writePassage': _CHAT,
    'codeDraft': _CHAT,
    'codeDraftBatch': _CHAT,
    'codeImprove': _CHAT,
    'codeExplain': _CHAT,
    'codeRevise': _CHAT,
    'appGenerate': _CHAT,
    'appRepair': _CHAT,
    'appPlan': _CHAT,
    'appChange': _CHAT,
    'appReview': _CHAT,
    'appResearchBuild': _BROWSER + ' and a chat model',
    'researchBrowser': _BROWSER,
    'researchCollect': _BROWSER,
    'researchSearch': _BROWSER,
    'researchRead': _BROWSER,
    'researchAssess': _BROWSER,
    'researchTask': _BROWSER,
    'skillSuggest': _CHAT,
    'pauseAutonomy': _AUTONOMY,
    'resumeAutonomy': _AUTONOMY,
    'directAutonomy': _AUTONOMY,
    'saveAutonomySettings': _AUTONOMY,
}


def blocked_action(action):
    """Return a clear message when an action cannot run on this profile.

    Returning None means "try it": the rest of the dashboard keeps its normal
    behaviour, including the model-size guard in assistant.load_engine().
    """
    reason = BLOCKED_ACTIONS.get(action) if enabled() else None
    if not reason:
        return None
    return ('{0} is not available on the Pi Zero W profile. It needs {1}. '
            'Chat with a small native .grove model, the local tools, history '
            'and the status panel still work. See docs/PI_ZERO_W.md.'
            ).format(action, reason)
