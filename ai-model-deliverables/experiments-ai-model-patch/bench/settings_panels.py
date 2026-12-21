"""Settings page: voice, training defaults and chat styles.

overview() reads everything for the page. handle() saves the voice and training defaults after validating each
value. A save writes only the fields listed here to settings.json, and updates the running config in place, so
chat and the Learn form pick it up at once. The voice service reads its settings when it starts, so a voice
change takes effect after that service restarts.
"""
import functools
import json
import os
import re
import subprocess
import time
from pathlib import Path

VOICE_NOTE = ('The device speaks with espeak-ng. Changes here take effect when the voice service restarts. '
              'The read-aloud voice voice-00 is not yet connected to the device.')
DEFAULT_VOICES = ['en-us', 'en-gb', 'en-gb-scotland', 'en-gb-x-rp', 'en-au', 'en-in']
DEFAULT_LIBRARY = 'experiments/ai-model-patch/data/public-corpus'
TRAINING_DEFAULTS = dict(steps=2000, width=128, heads=8, layers=3, context=64, rope=True, rate=0.0003)
LIMITS = dict(steps=(1, 2000), width=(2, 512), heads=(1, 32), layers=(1, 12), context=(1, 1024))
SPEED = (80, 300)
VOLUME = (0, 200)
LOG = Path('settings_changes.log')

# Chat styles ("vibes"). They are added to the profiles in settings.json; the header menu lists them.
PRESET_STYLES = {
    'Friendly': 'Answer warmly and plainly, in a conversational tone. Keep it to a few sentences unless asked for more.',
    'Step by step': 'Give the answer as numbered steps. Keep each step to one short sentence.',
    'Plain English': 'Use everyday words and avoid jargon. Explain any technical term in a few words.',
    'Formal': 'Answer in a formal, precise register with complete sentences and no contractions.',
}


@functools.lru_cache(maxsize=1)
def voice_choices():
    """English voices the device's espeak-ng offers. Falls back to a short built-in list."""
    try:
        out = subprocess.run(['espeak-ng', '--voices=en'], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return list(DEFAULT_VOICES)
    names = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) > 1 and re.fullmatch(r'en(-[a-z0-9]+)*', parts[1]) and parts[1] not in names:
            names.append(parts[1])
    return names or list(DEFAULT_VOICES)


def voice(cfg, choices=None):
    options = cfg.get('voice_service', {})
    return dict(
        speaker=bool(cfg.get('speaker')),
        device_voice=options.get('voice', 'en-us'),
        speed=options.get('speed', 160),
        volume=options.get('volume', 100),
        wake_phrase=options.get('wake', ''),
        choices=choices if choices is not None else voice_choices(),
        note=VOICE_NOTE,
    )


def training(log_path=Path('training.log')):
    if not log_path.exists():
        return dict(status='No training has run yet.', log=False)
    with log_path.open('rb') as file:
        file.seek(max(0, log_path.stat().st_size - 1024))
        lines = file.read().decode(errors='replace').splitlines()
    return dict(status=lines[-1] if lines else 'Training log is empty.', log=True)


def styles(cfg):
    result = []
    for name, prompt in cfg.get('profiles', {}).items():
        description = prompt.strip() or 'Standard answers.'
        result.append(dict(name=name, description=description[:160]))
    return result


def library(folder=DEFAULT_LIBRARY):
    manifest_path = Path(folder) / 'manifest.json'
    if not manifest_path.exists():
        return dict(installed=False, sources=[], totals={}, note='The public library is not built yet.')
    manifest = json.loads(manifest_path.read_text(encoding='utf8'))
    unique = {}
    for source in manifest['sources']:
        entry = unique.setdefault(source['id'], dict(id=source['id'], title=source['title'], subject=source['subject'],
                                                     license=source['license'], splits=[], characters=0))
        entry['splits'].append(source['split'])
        entry['characters'] = max(entry['characters'], source.get('characters', 0))
    sources = sorted(unique.values(), key=lambda item: (item['subject'], item['title']))
    return dict(installed=True, sources=sources, totals=manifest.get('totals', {}),
                note=manifest.get('split_rule', ''))


def overview(cfg, training_log=Path('training.log'), library_folder=None, choices=None):
    return dict(
        voice=voice(cfg, choices),
        training=training(training_log),
        training_defaults=dict(TRAINING_DEFAULTS, **cfg.get('training_defaults', {})),
        styles=styles(cfg),
        library=library(library_folder or cfg.get('public_library', DEFAULT_LIBRARY)),
    )


# ---- saving ------------------------------------------------------------------

def _int(value, name, low, high):
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValueError(f'{name} must be a whole number')
    if not low <= number <= high:
        raise ValueError(f'{name} must be between {low} and {high}')
    return number


def validate_training(values):
    clean = {}
    for name, (low, high) in LIMITS.items():
        clean[name] = _int(values.get(name), name, low, high)
    rope = values.get('rope')
    if isinstance(rope, str):
        rope = rope.lower() in ('1', 'true', 'on', 'yes')
    clean['rope'] = bool(rope)
    try:
        rate = float(values.get('rate'))
    except (TypeError, ValueError):
        raise ValueError('learning rate must be a number')
    if not 0 < rate <= 0.1:
        raise ValueError('learning rate must be above 0 and at most 0.1')
    clean['rate'] = rate
    if clean['width'] % clean['heads']:
        raise ValueError('width must be a multiple of heads')
    if clean['rope'] and (clean['width'] // clean['heads']) % 2:
        raise ValueError('rope needs an even head size (width divided by heads)')
    return clean


def _write(path, cfg, updates, summary):
    """Merge updates into settings.json, keeping every other key, then update the running config."""
    path = Path(path)
    data = json.loads(path.read_text(encoding='utf8')) if path.exists() else {}
    for key, value in updates.items():
        if isinstance(value, dict) and isinstance(data.get(key), dict):
            data[key].update(value)
        else:
            data[key] = value
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n', encoding='utf8')
    os.replace(temporary, path)
    for key, value in updates.items():
        if isinstance(value, dict) and isinstance(cfg.get(key), dict):
            cfg[key].update(value)
        else:
            cfg[key] = value
    with LOG.open('a', encoding='utf8') as file:
        file.write(json.dumps(dict(time=int(time.time()), change=summary, values=updates), ensure_ascii=False) + '\n')


VOICE_UNIT = 'grove-voice.service'


def restart_voice(runner=subprocess.run):
    """Restart the voice service after a voice save, but only if it is already running.

    A stopped or disabled service is left alone, so saving a voice never starts it.
    """
    try:
        state = runner(['systemctl', '--user', 'is-active', VOICE_UNIT], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return 'Saved. This device has no user service manager, so the voice service uses these settings when it starts.'
    if state.stdout.strip() != 'active':
        return 'Saved. The voice service is not running, so it uses these settings when it starts.'
    try:
        restarted = runner(['systemctl', '--user', 'restart', VOICE_UNIT], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as error:
        return f'Saved, but the voice service did not restart: {error}'
    if restarted.returncode:
        return 'Saved, but the voice service did not restart: ' + (restarted.stderr.strip() or 'unknown error')
    return 'Saved. The voice service restarted with the new voice.'


def save_voice(cfg, path, req, choices=None):
    choices = choices if choices is not None else voice_choices()
    name = str(req.get('voice', ''))
    if name not in choices:
        raise ValueError(f'voice must be one of: {", ".join(choices)}')
    updates = {'voice_service': dict(voice=name,
                                     speed=_int(req.get('speed'), 'speed', *SPEED),
                                     volume=_int(req.get('volume'), 'volume', *VOLUME))}
    _write(path, cfg, updates, 'save-voice')
    return updates['voice_service']


def save_training(cfg, path, req):
    updates = {'training_defaults': validate_training(req)}
    _write(path, cfg, updates, 'save-training')


def handle(cfg, path, req, choices=None, runner=subprocess.run):
    command = req.get('command')
    notice = None
    if command == 'save-voice':
        save_voice(cfg, path, req, choices)
        notice = restart_voice(runner)
    elif command == 'save-training':
        save_training(cfg, path, req)
    elif command != 'view':
        raise ValueError(f'unknown settings command: {command}')
    result = overview(cfg, choices=choices)
    if notice:
        result['notice'] = notice
    return result
