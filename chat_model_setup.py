"""Optional, explicitly approved local Ollama model setup; no shell execution."""
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import tempfile

MODELS = {
    'compact': ('Grove Chat · compact', 'qwen2.5:0.5b'),
    'standard': ('Grove Chat · standard', 'qwen2.5:1.5b'),
    'capable': ('Grove Chat · capable', 'qwen2.5:3b'),
    'advanced': ('Grove Chat · advanced', 'qwen2.5:7b'),
    'large': ('Grove Chat · large', 'qwen2.5:14b'),
}
# Conservative extra GiB for managed setup (download plus working headroom),
# not a RAM requirement or an exact Ollama blob size. Runtime needs 13 GiB.
MODEL_DISK = {'compact': 1, 'standard': 2, 'capable': 3, 'advanced': 6, 'large': 11}


def managed(name, location):
    return isinstance(name, str) and isinstance(location, str) and any(
        name == entry[0] and location == 'ollama:' + entry[1] for entry in MODELS.values())


def register(cfg, root):
    """Register only our known entries; never replace administrator settings."""
    marker = Path(root) / 'chat-model.json'
    try:
        if marker.stat().st_size > 1024:
            return
        data = json.loads(marker.read_text(encoding='utf8'))
        for key in data.get('models', []):
            if key in MODELS:
                name, tag = MODELS[key]
                cfg['models'].setdefault(name, 'ollama:' + tag)
    except (OSError, ValueError, TypeError, AttributeError):
        return


def pull(key, root, progress=None):
    progress = progress or (lambda *args: None)
    if not isinstance(key, str) or key not in MODELS:
        raise ValueError('Choose a supported model size.')
    name, tag = MODELS[key]
    progress('downloading_model')
    conn = HTTPConnection('127.0.0.1', 11434, timeout=60)
    try:
        conn.request('POST', '/api/pull', json.dumps({'model':tag, 'stream':True}), {'Content-Type':'application/json'})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError('Ollama rejected the download (HTTP %s).' % response.status)
        success = False
        while True:
            line = response.readline(65537)
            if not line:
                break
            if len(line) > 65536 or not line.endswith(b'\n'):
                raise ValueError('Invalid Ollama download response.')
            event = json.loads(line)
            if not isinstance(event, dict):
                raise ValueError('Invalid Ollama download response.')
            if event.get('error'):
                raise ValueError('Ollama download failed: ' + str(event['error'])[:200])
            completed, total = event.get('completed'), event.get('total')
            if type(completed) is int and type(total) is int and 0 <= completed <= total <= 50 * 1024**3 and total:
                progress('downloading_model', completed, total)
            if event.get('status') == 'success':
                success = True
        if not success:
            raise ValueError('Download ended before Ollama reported success.')
    except (OSError, HTTPException, json.JSONDecodeError) as exc:
        raise ValueError('Cannot reach the local Ollama runtime or download the model. Check the runtime and internet connection, then retry.') from exc
    finally:
        conn.close()
    progress('registering_model')
    root = Path(root)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    # One model setup job runs at a time. Preserve any previously registered size.
    cfg = {'models': {}}
    register(cfg, root)
    keys = [k for k, (n, _) in MODELS.items() if n in cfg['models']]
    if key not in keys:
        keys.append(key)
    fd, tmp = tempfile.mkstemp(dir=root, prefix='.chat-model-')
    try:
        with os.fdopen(fd, 'w', encoding='utf8') as output:
            json.dump({'models':keys}, output)
        os.replace(tmp, root / 'chat-model.json')
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return {'message':name + ' is ready. Select it in Conversation settings.', 'model':key, 'model_name':name}
