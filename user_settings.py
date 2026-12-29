"""Owner JSON config files, manageable from the dashboard settings menu.

Grove's user-changeable configuration lives in JSON files. Two of them
already have dedicated panels in Conversation settings:

- ``grove-data/improvement/autonomy-settings.json`` (idle goals, budgets)
  — see ``autonomy_settings.py``;
- ``grove-data/chat-routing.json`` (Auto model selection) — see
  ``chat_routing.py``.

The remaining owner-edited files at the workspace root are managed here,
from the same settings menu ("JSON config files"):

- ``settings.json`` — models, internet/web access, profiles, knowledge,
  voice/camera/LED hardware, ``ollama_context`` and runtime roots;
- ``improvement.json`` — the autonomous-development plan (model, tasks,
  planner switches, budgets), validated by the canonical
  ``daily_improvement.validate_plan``;
- ``commands.json`` — spoken-command phrases.

Generated state (ledgers, reports, job folders, the chat-model marker,
exported inventories) is deliberately *not* editable here: it is written
by Grove, not configured by the owner. Bundled reference data
(``countries.json``, releases, experiments) is likewise out of scope.

``load_all``/``save_all`` are the whole surface. Every file carries a
content-hash ``revision``: a save whose revision no longer matches the
file on disk raises ``SettingsConflict`` and writes nothing, so two tabs
(or a tab and a hand edit) cannot silently overwrite each other — the
same contract as the autonomy-settings panel. Saves are atomic
(``cluster_setup.private_json``: temp file, fsync, replace) and validate
*every* file before writing *any*. Unknown keys are preserved verbatim;
only the known keys below are type-checked. If a file is not valid JSON
at load time the error is reported and the owner fixes that one line by
hand once — the menu never guesses at a repair.

Stdlib only at import time; the improvement-plan validator is imported
lazily inside ``validate`` so importing this module stays cheap.
"""
import copy
import hashlib
import json
from pathlib import Path

MAX_BYTES = 1024 * 1024

FILES = {
    'settings': 'settings.json',
    'improvement': 'improvement.json',
    'commands': 'commands.json',
}

# settings.json keys whose values are filesystem paths (or null).
_PATH_KEYS = ('index', 'studio_index', 'packs_db', 'cluster_inventory',
              'cluster_state', 'chat_runtime_root', 'chat_routing_root', 'bench')

_SEARCH_PROVIDERS = ('', 'builtin', 'duckduckgo', 'brave', 'searxng')


class SettingsConflict(ValueError):
    """A file changed on disk since it was loaded; nothing was written."""


def _path(root, name):
    return Path(root) / FILES[name]


def _read(root, name):
    """(data, revision) for one file; a missing file reads as {}, created on save."""
    path = _path(root, name)
    if path.is_symlink():
        raise ValueError('%s must not be a symlink' % FILES[name])
    if not path.exists():
        return {}, hashlib.sha256(b'').hexdigest()
    raw = path.read_bytes()
    if len(raw) > MAX_BYTES:
        raise ValueError('%s is too large' % FILES[name])
    try:
        data = json.loads(raw.decode('utf8'))
    except (ValueError, UnicodeDecodeError) as error:
        raise ValueError('%s is not valid JSON: %s' % (FILES[name], error)) from error
    if not isinstance(data, dict):
        raise ValueError('%s must contain a JSON object' % FILES[name])
    return data, hashlib.sha256(raw).hexdigest()


def load_all(root):
    """All managed files as ``{name: {data, revision}}``."""
    return {name: dict(zip(('data', 'revision'), _read(root, name), strict=False)) for name in FILES}


def _int(value, low, high):
    return type(value) is int and low <= value <= high


def _str_map(data, key, max_entries, max_key, max_value):
    value = data.get(key)
    if value is None:
        return
    if not isinstance(value, dict) or len(value) > max_entries:
        raise ValueError('%s must be an object with at most %d entries' % (key, max_entries))
    for name, item in value.items():
        if not isinstance(name, str) or not 1 <= len(name) <= max_key \
                or not isinstance(item, str) or len(item) > max_value:
            raise ValueError('%s entries must be short names with text values' % key)


def _validate_settings(data):
    internet = data.get('internet', True)
    if internet is not False and internet is not True and not isinstance(internet, dict):
        raise ValueError('internet must be true, false or an object')
    if isinstance(internet, dict):
        if 'enabled' in internet and type(internet['enabled']) is not bool:
            raise ValueError('internet.enabled must be true or false')
        search = internet.get('search', {})
        if not isinstance(search, dict):
            raise ValueError('internet.search must be an object')
        provider = search.get('provider', '')
        if provider not in _SEARCH_PROVIDERS:
            raise ValueError('internet.search.provider must be builtin, duckduckgo, brave or searxng')
        for key in ('key_env', 'url'):
            if key in search and (not isinstance(search[key], str) or len(search[key]) > 2000):
                raise ValueError('internet.search.%s must be text up to 2000 characters' % key)
    if 'speaker' in data and type(data['speaker']) is not bool:
        raise ValueError('speaker must be true or false')
    if 'led_pin' in data and data['led_pin'] is not None and not _int(data['led_pin'], 0, 9999):
        raise ValueError('led_pin must be null or a pin number')
    if 'camera' in data and data['camera'] is not None \
            and not isinstance(data['camera'], str) and not _int(data['camera'], 0, 99):
        raise ValueError('camera must be null, a device path or a camera index')
    if isinstance(data.get('camera'), str) and len(data['camera']) > 500:
        raise ValueError('camera must be up to 500 characters')
    if 'labels' in data and data['labels'] is not None \
            and (not isinstance(data['labels'], str) or len(data['labels']) > 500):
        raise ValueError('labels must be null or a path up to 500 characters')
    if 'vosk' in data and data['vosk'] is not None \
            and (not isinstance(data['vosk'], str) or len(data['vosk']) > 1000):
        raise ValueError('vosk must be null or a model directory path')
    _str_map(data, 'models', 200, 200, 1000)
    _str_map(data, 'profiles', 100, 200, 8000)
    _str_map(data, 'knowledge', 1000, 500, 8000)
    _str_map(data, 'aliases', 200, 500, 500)
    examples = data.get('intent_examples')
    if examples is not None:
        if not isinstance(examples, dict) or len(examples) > 100:
            raise ValueError('intent_examples must be an object with at most 100 intents')
        for intent, phrases in examples.items():
            if not isinstance(intent, str) or not 1 <= len(intent) <= 200 \
                    or not isinstance(phrases, list) or len(phrases) > 50 \
                    or not all(isinstance(p, str) and len(p) <= 500 for p in phrases):
                raise ValueError('intent_examples phrases must be lists of short texts')
    if 'ollama_context' in data and not _int(data['ollama_context'], 16, 1048576):
        raise ValueError('ollama_context must be an integer from 16 to 1048576')
    voice = data.get('voice_service')
    if voice is not None:
        if not isinstance(voice, dict):
            raise ValueError('voice_service must be an object')
        for key in ('wake', 'session', 'model', 'profile', 'voice'):
            if key in voice and (not isinstance(voice[key], str) or len(voice[key]) > 200):
                raise ValueError('voice_service.%s must be text up to 200 characters' % key)
        for key, low, high in (('volume', 0, 1000), ('speed', 40, 1000), ('threshold', 0, 1000000)):
            if key in voice and not _int(voice[key], low, high):
                raise ValueError('voice_service.%s is out of range' % key)
        for key in ('button_pin', 'status_pin'):
            if key in voice and voice[key] is not None and not _int(voice[key], 0, 9999):
                raise ValueError('voice_service.%s must be null or a pin number' % key)
    for key in _PATH_KEYS:
        if key in data and data[key] is not None \
                and (not isinstance(data[key], str) or len(data[key]) > 1000):
            raise ValueError('%s must be null or a path up to 1000 characters' % key)


def _validate_commands(data):
    if len(data) > 1000:
        raise ValueError('commands.json has too many commands')
    for name, phrases in data.items():
        if not isinstance(name, str) or not 1 <= len(name) <= 200 \
                or not isinstance(phrases, list) or len(phrases) > 100 \
                or not all(isinstance(p, str) and 1 <= len(p) <= 500 for p in phrases):
            raise ValueError('each command must map a short name to short phrases')


def _validate_improvement(data):
    # The canonical plan validator is the authority: anything the idle
    # planner would reject is rejected here, before anything is written.
    from daily_improvement import validate_plan
    validate_plan(copy.deepcopy(data))


def validate(name, data):
    """Raise ValueError unless ``data`` is acceptable for managed file ``name``."""
    if name not in FILES:
        raise ValueError('Unknown settings file: %s' % name)
    if not isinstance(data, dict):
        raise ValueError('%s must contain a JSON object' % FILES[name])
    if name == 'settings':
        _validate_settings(data)
    elif name == 'commands':
        _validate_commands(data)
    else:
        _validate_improvement(data)


def save_all(root, files):
    """Validate and atomically save ``{name: {data, revision}}``; return fresh load.

    Every revision is checked and every document validated before the
    first write, so a conflict or an invalid file writes nothing at all.
    """
    if not isinstance(files, dict):
        raise ValueError('settings must be an object')
    unknown = set(files) - set(FILES)
    if unknown:
        raise ValueError('Unknown settings file: %s' % ', '.join(sorted(unknown)))
    prepared = {}
    for name in FILES:
        entry = files.get(name)
        if not isinstance(entry, dict) or not isinstance(entry.get('data'), dict) \
                or not isinstance(entry.get('revision'), str):
            raise ValueError('Missing %s data or revision' % FILES[name])
        _, current = _read(root, name)
        if entry['revision'] != current:
            raise SettingsConflict(
                '%s changed since it was loaded; reload settings and merge before saving.'
                % FILES[name])
        validate(name, entry['data'])
        text = json.dumps(entry['data'], indent=2) + '\n'
        if len(text.encode('utf8')) > MAX_BYTES:
            raise ValueError('%s would exceed the 1 MiB limit' % FILES[name])
        prepared[name] = entry['data']
    from cluster_setup import private_json
    for name, data in prepared.items():
        private_json(_path(root, name), data)
    return load_all(root)
