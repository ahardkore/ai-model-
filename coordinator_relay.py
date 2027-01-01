"""Coordinator chat relay: plain questions from a model-less Grove.

A worker-side dashboard with no chat model (for example a Pi Zero W)
forwards plain questions to the coordinator, which answers with its own
configured models. The coordinator endpoint requires a registered
worker's existing enrollment token; slash commands are refused so the
relay can only ever ask questions. Stdlib-only and fail-silent on the
client side: any problem returns None and the local dashboard keeps its
existing "no model" behaviour.

Worker configuration (App settings -> environment, or service env):
  GROVE_COORDINATOR_URL   e.g. http://192.168.1.50:8080  (the Pi 5)
  GROVE_WORKER_TOKEN      the worker's enrollment token
                          (or GROVE_RELAY_TOKEN to use a separate one
                          registered the same way)
  GROVE_RELAY_TIMEOUT     seconds, 5-300, default 120
"""
import hmac
import json
import os
import urllib.request
from pathlib import Path

_MAX_TEXT = 8000
_MAX_BODY = 32768
_MAX_ANSWER = 65536


def _config(environ=None):
    env = os.environ if environ is None else environ
    url = str(env.get('GROVE_COORDINATOR_URL', '') or '').strip()
    token = str(env.get('GROVE_RELAY_TOKEN') or env.get('GROVE_WORKER_TOKEN') or '').strip()
    if not url or not token or len(url) > 300:
        return None
    if not url.startswith(('http://', 'https://')):
        return None
    try:
        timeout = int(env.get('GROVE_RELAY_TIMEOUT', '') or 120)
    except (TypeError, ValueError):
        timeout = 120
    timeout = max(5, min(300, timeout))
    return url.rstrip('/'), token, timeout


def configured(environ=None):
    """True when a coordinator URL and token are configured."""
    return _config(environ) is not None


def ask(text, opener=None, environ=None):
    """Ask the coordinator; return ('Coordinator relay', answer) or None."""
    cfg = _config(environ)
    if cfg is None:
        return None
    url, token, timeout = cfg
    payload = json.dumps({'text': str(text)[:_MAX_TEXT]}).encode('utf-8')
    request = urllib.request.Request(
        url + '/worker-relay', data=payload, method='POST',
        headers={'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'})
    open_fn = opener or urllib.request.urlopen
    try:
        with open_fn(request, timeout=timeout) as response:
            raw = response.read(_MAX_ANSWER + 4096)
        data = json.loads(raw.decode('utf-8'))
    except Exception:
        return None
    answer = data.get('answer') if isinstance(data, dict) else None
    if not isinstance(answer, str) or not answer.strip():
        return None
    return 'Coordinator relay', answer[:_MAX_ANSWER]


def _env_tokens(env_path, environ):
    values = {}
    try:
        for line in Path(env_path).read_text(encoding='utf-8', errors='replace').splitlines():
            name, sep, value = line.partition('=')
            if sep and name.strip():
                values[name.strip()] = value.strip()
    except OSError:
        pass
    for name, value in (environ or {}).items():
        if str(name).startswith('GROVE_WORKER_TOKEN'):
            values[str(name)] = str(value)
    return values


def worker_id_for_token(token, inventory_path=None, env_path=None, environ=None):
    """Map a bearer token to its enrolled worker id, or None (fail closed)."""
    if not isinstance(token, str) or not token or len(token) > 256:
        return None
    env = os.environ if environ is None else environ
    inventory = Path(inventory_path) if inventory_path else Path(__file__).resolve().parent / 'cluster.json'
    env_file = Path(env_path) if env_path else Path.home() / '.config' / 'grove' / 'cluster.env'
    try:
        from cluster_client import load_inventory
        workers = load_inventory(inventory)
    except Exception:
        return None
    values = _env_tokens(env_file, env)
    for row in workers:
        expected = values.get(str(row.get('token_env', '')))
        if expected and hmac.compare_digest(token, expected):
            return str(row['id'])
    return None


def handle_relay(body, authorization, ask_fn, inventory_path=None, env_path=None, environ=None):
    """Pure coordinator-side relay logic: (status, payload) for the endpoint.

    ask_fn(text, worker_id) must return (route, answer). Only plain
    questions are accepted; slash commands and oversized bodies refused.
    """
    token = ''
    if isinstance(authorization, str):
        scheme, _, rest = authorization.partition(' ')
        if scheme.lower() == 'bearer':
            token = rest.strip()
    worker_id = worker_id_for_token(token, inventory_path, env_path, environ)
    if worker_id is None:
        return 401, dict(error='Worker authentication required')
    if not isinstance(body, (bytes, bytearray)) or not body or len(body) > _MAX_BODY:
        return 400, dict(error='Invalid relay request size')
    try:
        data = json.loads(bytes(body).decode('utf-8'))
    except (ValueError, UnicodeError):
        return 400, dict(error='Invalid relay request')
    text = data.get('text') if isinstance(data, dict) else None
    if not isinstance(text, str) or not text.strip() or len(text) > _MAX_TEXT:
        return 400, dict(error='Enter a question up to 8,000 characters')
    if text.lstrip().startswith('/'):
        return 400, dict(error='The relay accepts plain questions only')
    try:
        route, answer = ask_fn(text.strip(), worker_id)
    except ValueError as error:
        return 400, dict(error=str(error)[:300])
    except Exception:
        return 500, dict(error='Coordinator could not answer')
    if not isinstance(answer, str) or not answer.strip():
        return 500, dict(error='Coordinator could not answer')
    return 200, dict(route=str(route)[:120], answer=answer[:_MAX_ANSWER])
