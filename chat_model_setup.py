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
    'dolphin3': ('Grove Chat · Dolphin 3.0 8B', 'dolphin3:8b'),
    'qwen25_coder_7b': ('Grove Chat · Qwen2.5-Coder 7B abliterated', 'huihui_ai/qwen2.5-coder-abliterate:7b'),
    'qwen25_coder_14b': ('Grove Chat · Qwen2.5-Coder 14B abliterated', 'huihui_ai/qwen2.5-coder-abliterate:14b'),
    'qwen3_coder_30b': ('Grove Chat · Qwen3-Coder 30B abliterated', 'huihui_ai/qwen3-coder-abliterated:30b'),
}
# Conservative extra GiB for managed setup (download plus working headroom),
# not a RAM requirement or an exact Ollama blob size. Runtime needs 13 GiB.
MODEL_DISK = {'compact': 1, 'standard': 2, 'capable': 3, 'advanced': 6, 'large': 11,
              'dolphin3': 6, 'qwen25_coder_7b': 6, 'qwen25_coder_14b': 11, 'qwen3_coder_30b': 23}
# Conservative local admission defaults, not measured RAM requirements or a
# guarantee of fit/quality. Context caps are published Ollama tag guidance;
# Grove's adapter defaults to 8192 tokens. Unknown/custom/cluster models have
# no inferred profile. Coding suitability is for structured autonomy drafts.
MIB = 1024**2
GIB = 1024**3
MODEL_PROFILES = {
    'compact': dict(min_memory_bytes=1200*MIB, context_tokens=32768, coding='limited', autonomy_coding=False),
    'standard': dict(min_memory_bytes=3000*MIB, context_tokens=32768, coding='limited', autonomy_coding=False),
    'capable': dict(min_memory_bytes=4*GIB, context_tokens=32768, coding='limited', autonomy_coding=True),
    'advanced': dict(min_memory_bytes=8*GIB, context_tokens=32768, coding='general', autonomy_coding=True),
    'large': dict(min_memory_bytes=16*GIB, context_tokens=32768, coding='general', autonomy_coding=True),
    'dolphin3': dict(min_memory_bytes=8*GIB, context_tokens=131072, coding='general', autonomy_coding=True),
    'qwen25_coder_7b': dict(min_memory_bytes=8*GIB, context_tokens=32768, coding='specialized', autonomy_coding=True),
    'qwen25_coder_14b': dict(min_memory_bytes=16*GIB, context_tokens=32768, coding='specialized', autonomy_coding=True),
    'qwen3_coder_30b': dict(min_memory_bytes=24*GIB, context_tokens=262144, coding='specialized', autonomy_coding=True),
}


# Known LookAtMyQuant (LAMQ) builds by served model-id basename (lamq serve
# reports the basename unless started with --model-id). Unlike the Ollama
# profiles above these are not Grove-managed downloads: lamq serve loads the
# weights itself, streams cold experts from disk under a memory preset, and
# keeps the embedding/fact tables on disk at 0 MB RAM, so the minimums are
# the published streaming/resident floors, not the full checkpoint size.
# context_tokens is LAMQ's server --context default (32768), which the owner
# can raise when starting lamq serve; unknown LAMQ ids keep owner control.
LAMQ_PROFILES = {
    'Gemma-4-26B-A4B-LookAtMyQuant-7.0GB': dict(min_memory_bytes=4*GIB, context_tokens=32768, coding='general', autonomy_coding=True),
    'Gemma-4-26B-A4B-LookAtMyQuant-8.5GB': dict(min_memory_bytes=6*GIB, context_tokens=32768, coding='general', autonomy_coding=True),
    'Gemma-4-26B-A4B-LookAtMyQuant-11.0GB': dict(min_memory_bytes=12*GIB, context_tokens=32768, coding='general', autonomy_coding=True),
    'Qwen4-35B-A3B-LookAtMyQuant-3.5-17.1GB': dict(min_memory_bytes=4*GIB, context_tokens=32768, coding='specialized', autonomy_coding=True),
    'Qwen4-35B-A3B-LookAtMyQuant-5.3-17.5GB': dict(min_memory_bytes=6*GIB, context_tokens=32768, coding='specialized', autonomy_coding=True),
    'Qwen4-35B-A3B-LookAtMyQuant-11.8GB': dict(min_memory_bytes=12*GIB, context_tokens=32768, coding='specialized', autonomy_coding=True),
    'Qwen4-35B-A3B-LookAtMyQuant-14.0GB': dict(min_memory_bytes=14*GIB, context_tokens=32768, coding='specialized', autonomy_coding=True),
    'Qwen4-35B-A3B-LookAtMyQuant-18.6GB': dict(min_memory_bytes=19*GIB, context_tokens=32768, coding='specialized', autonomy_coding=True),
}


def model_profile(location):
    """Return a copy for an exact known local Ollama tag, including owner aliases."""
    if not isinstance(location, str):
        return None
    if location.startswith('lamq:'):
        try:
            from lamq88 import parse_location
            (scheme, host, port, prefix), model = parse_location(location[5:])
        except Exception:
            return None
        if not model:
            return None
        profile = LAMQ_PROFILES.get(model.rsplit('/', 1)[-1])
        if not profile:
            return None
        profile = dict(profile)
        # A LAMQ server on another machine carries its own weights; the
        # coordinator's free RAM is the wrong admission test there. Only a
        # loopback server shares this machine's memory budget.
        bare = host.strip('[]').casefold()
        if bare not in ('127.0.0.1', 'localhost', '::1'):
            profile['min_memory_bytes'] = 0
        return profile
    if not location.startswith('ollama:'):
        return None
    for key, (_, tag) in MODELS.items():
        if location == 'ollama:'+tag:
            return dict(MODEL_PROFILES[key])
    return None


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
        raise ValueError('Choose a supported model.')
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
