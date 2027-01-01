"""Optional LookAtMyQuant (LAMQ) chat adapter. No downloads or discovery scans.

LAMQ (https://github.com/ShinMegamiBoson/lookatmyquant) is a trellis
quantization compiler/runtime whose ``lamq serve`` exposes a standard
OpenAI-compatible API: ``POST /v1/chat/completions`` (SSE streaming),
``GET /v1/models`` and ``GET /health`` on 127.0.0.1:8080 by default. This
adapter talks to that API so Grove can use LAMQ models exactly like Ollama
models, with one crucial difference for RAM-starved machines: the weights
live in the ``lamq serve`` process (which can stream cold experts from SSD
under a capped memory preset, or run on a completely different Mac/NVIDIA
worker), while Grove only holds the streamed reply text.

A Grove model location is ``lamq:<remainder>`` where the remainder is either

* a model id served by the default local endpoint
  (``lamq:Gemma-4-26B-A4B-LookAtMyQuant-7.0GB``), or empty to use the single
  model the server reports (``lamq:``), or
* a server URL plus model id for a LAMQ worker on another machine
  (``lamq:http://192.168.1.20:8080/Gemma-4-26B-A4B-LookAtMyQuant-7.0GB``).

The default endpoint is ``GROVE_LAMQ_URL`` when set, otherwise
``http://GROVE_LAMQ_HOST:GROVE_LAMQ_PORT`` (defaults 127.0.0.1:8080). When
the server binds a non-loopback address it requires ``LAMQ_API_KEY``; send
the same key from here with ``GROVE_LAMQ_API_KEY`` (preferred) or
``LAMQ_API_KEY``. Keys are never logged.

Thinking-model output arrives split into ``reasoning_content`` and
``content`` deltas. Grove answers come from ``content`` only, mirroring how
the dashboard already treats reasoning separately; reasoning bytes still
count toward the response size cap so a runaway trace cannot grow Grove's
own memory without bound.
"""

from http.client import HTTPConnection, HTTPSConnection, HTTPException, RemoteDisconnected
import json
import os
import socket
import threading
import time
from urllib.parse import unquote, urlsplit

MAX_RESPONSE = 4 * 1024 * 1024
# Time allowed between two parts of one reply, not for the whole reply: a
# cold expert-streaming load can take minutes, and a long answer is many
# chunks (plus the server's SSE keepalives).
REQUEST_TIMEOUT = 600
DEFAULT_HOST = '127.0.0.1'
DEFAULT_PORT = 8080
DEFAULT_OUTPUT = 512
MIN_TIMEOUT = 30
MAX_TIMEOUT = 7200
REASONING_EFFORTS = ('none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max')


def request_timeout():
    """Wait budget in seconds, from GROVE_LAMQ_TIMEOUT when it is set."""
    raw = os.environ.get('GROVE_LAMQ_TIMEOUT')
    if raw is None or not raw.strip():
        return REQUEST_TIMEOUT
    try:
        seconds = int(raw)
    except ValueError as error:
        raise ValueError('GROVE_LAMQ_TIMEOUT must be %d–%d seconds' % (MIN_TIMEOUT, MAX_TIMEOUT)) from error
    if not MIN_TIMEOUT <= seconds <= MAX_TIMEOUT:
        raise ValueError('GROVE_LAMQ_TIMEOUT must be %d–%d seconds' % (MIN_TIMEOUT, MAX_TIMEOUT))
    return seconds


def _reasoning_effort():
    raw = os.environ.get('GROVE_LAMQ_REASONING_EFFORT')
    if raw is None or not raw.strip():
        return None
    effort = raw.strip().casefold()
    if effort not in REASONING_EFFORTS:
        raise ValueError('GROVE_LAMQ_REASONING_EFFORT must be one of: ' + ', '.join(REASONING_EFFORTS))
    return effort


def _api_key():
    for name in ('GROVE_LAMQ_API_KEY', 'LAMQ_API_KEY'):
        value = os.environ.get(name)
        if value is not None and value.strip():
            key = value.strip()
            if not key.isascii() or any(char.isspace() for char in key):
                raise ValueError(name + ' must be a single ASCII token without spaces')
            return key
    return None


def _env_base():
    """(scheme, host, port, path prefix) for the default local endpoint."""
    url = os.environ.get('GROVE_LAMQ_URL')
    if url is not None and url.strip():
        return _split_base(url.strip(), 'GROVE_LAMQ_URL')
    host = os.environ.get('GROVE_LAMQ_HOST', DEFAULT_HOST).strip() or DEFAULT_HOST
    port_raw = os.environ.get('GROVE_LAMQ_PORT')
    if port_raw is None or not port_raw.strip():
        port = DEFAULT_PORT
    else:
        try:
            port = int(port_raw)
        except ValueError as error:
            raise ValueError('GROVE_LAMQ_PORT must be an integer from 1 to 65535') from error
        if not 1 <= port <= 65535:
            raise ValueError('GROVE_LAMQ_PORT must be an integer from 1 to 65535')
    if ':' in host and not host.startswith('['):
        host = '[' + host + ']'
    return ('http', host, port, '')


def _split_base(value, label):
    """Split an absolute http(s) base URL into (scheme, host, port, prefix)."""
    if not isinstance(value, str) or not value.strip() or len(value) > 1000:
        raise ValueError(label + ' must be an http:// or https:// URL of at most 1000 characters')
    if any(char.isspace() or ord(char) < 32 for char in value):
        raise ValueError(label + ' must not contain whitespace')
    parts = urlsplit(value.strip())
    if parts.scheme not in ('http', 'https') or not parts.hostname:
        raise ValueError(label + ' must be an http:// or https:// URL with a host')
    if parts.username or parts.password:
        raise ValueError(label + ' must not embed credentials; use GROVE_LAMQ_API_KEY')
    if parts.query or parts.fragment:
        raise ValueError(label + ' must not contain a query or fragment')
    try:
        port = parts.port
    except ValueError as error:
        raise ValueError(label + ' has an invalid port') from error
    scheme = parts.scheme
    host = parts.hostname.lower()
    display_host = '[' + host + ']' if ':' in host else host
    return (scheme, display_host, port or (443 if scheme == 'https' else 80), parts.path.rstrip('/'))


def parse_location(remainder):
    """Parse the text after ``lamq:`` into ((scheme, host, port, prefix), model|None).

    With no URL the model is the whole remainder (empty means: discover the
    server's single model). With an http(s) URL the host/port/prefix come
    from the URL and everything after the first path slash is the model id,
    which may itself contain slashes (a full Hugging Face id).
    """
    if remainder is None:
        remainder = ''
    if not isinstance(remainder, str) or len(remainder) > 1000:
        raise ValueError('Specify a LAMQ model id or server URL after lamq: (at most 1000 characters)')
    text = remainder.strip()
    if any(char.isspace() for char in text):
        raise ValueError('The LAMQ location after lamq: must not contain whitespace')
    lowered = text.casefold()
    if lowered.startswith(('http://', 'https://')):
        scheme, host, port, path = _split_base(text, 'The LAMQ server URL')
        model = unquote(path).strip('/') or None
        return ((scheme, host, port, ''), model)
    if '://' in text:
        raise ValueError('LAMQ server URLs must start with http:// or https://')
    if text.startswith('//'):
        raise ValueError('Specify a LAMQ model id or a full http:// server URL after lamq:')
    return (_env_base(), text or None)


def _base_url(base):
    scheme, host, port, prefix = base
    default_port = 443 if scheme == 'https' else 80
    authority = host if port == default_port else '%s:%d' % (host, port)
    return '%s://%s%s' % (scheme, authority, prefix)


def _connect(base, timeout):
    scheme, host, port, _prefix = base
    factory = HTTPSConnection if scheme == 'https' else HTTPConnection
    return factory(host, port, timeout=timeout)


def _headers(extra=None):
    headers = {'Content-Type': 'application/json'}
    key = _api_key()
    if key:
        headers['Authorization'] = 'Bearer ' + key
    if extra:
        headers.update(extra)
    return headers


def _error_message(data):
    """Best-effort message text from an OpenAI/LAMQ error payload."""
    if isinstance(data, dict):
        error = data.get('error')
        if isinstance(error, dict):
            message = error.get('message') or error.get('detail')
            if isinstance(message, str) and message.strip():
                return message.strip()
        elif isinstance(error, str) and error.strip():
            return error.strip()
        for field in ('message', 'detail'):
            value = data.get(field)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return None


def _get_json(base, path, timeout=30):
    conn = _connect(base, timeout)
    try:
        conn.request('GET', base[3] + path, headers=_headers())
        response = conn.getresponse()
        raw = response.read(262145)
        if response.status != 200:
            message = None
            try:
                message = _error_message(json.loads(raw))
            except ValueError:
                pass
            raise ValueError('LAMQ server at %s returned HTTP %s%s' % (
                _base_url(base), response.status,
                ': ' + message[:200] if message else ''))
        if len(raw) > 262144:
            raise ValueError('LAMQ server response exceeds the 256 KiB limit')
        return json.loads(raw)
    except (OSError, HTTPException, json.JSONDecodeError) as exc:
        if isinstance(exc, ValueError) and str(exc).startswith('LAMQ'):
            raise
        raise ValueError('Cannot read the LAMQ server at %s. Start it with '
                         '"lamq serve <model> --port %s" and retry.' % (_base_url(base), base[2])) from exc
    finally:
        conn.close()


def _resolve_base(location):
    """Base tuple for None (default endpoint), a bare server URL (its path
    is a mount prefix), or a ``lamq:`` remainder (model id discarded)."""
    if location is None:
        return _env_base()
    if isinstance(location, str) and location.strip().casefold().startswith(('http://', 'https://')):
        return _split_base(location.strip(), 'The LAMQ server URL')
    base, _model = parse_location(location)
    return base


def models(location=None):
    """Model ids reported by a LAMQ server (``location`` is a base URL, a
    full ``lamq:`` remainder, or None for the default endpoint)."""
    base = _resolve_base(location)
    data = _get_json(base, '/v1/models')
    rows = data.get('data') if isinstance(data, dict) else None
    if not isinstance(rows, list):
        raise ValueError('Unexpected LAMQ /v1/models response from %s' % _base_url(base))
    return [row['id'] for row in rows if isinstance(row, dict) and isinstance(row.get('id'), str) and row['id']]


def health(location=None):
    """True when a LAMQ server answers /health (or /v1/health)."""
    try:
        if location is None:
            base = _env_base()
        elif isinstance(location, str) and '://' in location:
            base, _model = parse_location(location)
            if location.casefold().endswith(('/v1', '/v1/models', '/health', '/v1/health')):
                base = _split_base(location.rsplit('/', 1)[0] if '/v1' in location.casefold()
                                     else location, 'The LAMQ server URL')
        else:
            base, _model = parse_location(location or '')
        for path in ('/health', '/v1/health'):
            try:
                data = _get_json(base, path, timeout=10)
                return isinstance(data, dict) and data.get('status') == 'ok'
            except ValueError:
                continue
        return False
    except Exception:
        return False


def _content_text(value):
    """Text from an OpenAI content field (string, or text-part list)."""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts = []
        for item in value:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and item.get('type') in ('text', 'output_text') \
                    and isinstance(item.get('text'), str):
                parts.append(item['text'])
        return ''.join(parts)
    return None


def complete(tag, question, policy, recent, context=8192, max_tokens=None, on_chunk=None):
    """Ask a LAMQ-served model one question with Grove's system policy.

    ``tag`` is the remainder after ``lamq:`` (see module docstring);
    ``context`` is accepted for signature parity with the Ollama adapter —
    the LAMQ server enforces its own --context and refuses over-long
    prompts, which this adapter surfaces as an error instead of truncating.
    """
    base, model = parse_location(tag)
    if not model:
        try:
            available = models(_base_url(base))
        except ValueError as exc:
            raise ValueError('No model was named after lamq: and the LAMQ server at %s '
                             'could not list its model. Start it with "lamq serve <model>" '
                             'or name a model after lamq:.' % _base_url(base)) from exc
        if not available:
            raise ValueError('The LAMQ server at %s reports no model. Pick a model after lamq:.' % _base_url(base))
        model = available[0]
    if not isinstance(question, str) or not question.strip():
        raise ValueError('Ask the LAMQ model a non-empty question.')
    messages = [{"role": "system", "content": policy}] if policy else []
    for q, a in reversed(recent or []):
        messages.extend(
            [{"role": "user", "content": q}, {"role": "assistant", "content": a}]
        )
    messages.append({"role": "user", "content": question})
    tokens = DEFAULT_OUTPUT if max_tokens is None else int(max_tokens)
    if not 1 <= tokens <= 4096:
        raise ValueError('Output budget must be between 1 and 4096 tokens')
    payload = dict(
        model=model,
        messages=messages,
        stream=True,
        temperature=0,
        max_tokens=tokens,
    )
    effort = _reasoning_effort()
    if effort:
        payload['reasoning_effort'] = effort
    limit = request_timeout()
    conn = _connect(base, limit)
    try:
        conn.request(
            "POST",
            base[3] + "/v1/chat/completions",
            json.dumps(payload).encode(),
            _headers(),
        )
        # Keep our own reference: getresponse() drops conn.sock when the server closes.
        sock = conn.sock
        response = conn.getresponse()
        if response.status != 200:
            detail = response.read(65536).decode('utf8', 'replace')
            message = None
            try:
                message = _error_message(json.loads(detail))
            except ValueError:
                pass
            raise ValueError("LAMQ: %s" % (message or detail.strip()[:200] or response.status))
        parts, size, done = [], 0, False
        saw_reasoning = False
        finished = False
        deadline = time.monotonic() + limit * 3
        # readline() blocks until a newline arrives, so a server that trickles
        # bytes without one could hold the reply far past the deadline. The
        # watchdog closes the socket at the deadline, which unblocks the read.
        expired = threading.Event()

        def expire():
            expired.set()
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except (OSError, AttributeError):
                pass

        watchdog = threading.Timer(limit * 3, expire)
        watchdog.daemon = True
        watchdog.start()
        try:
            while True:
                line = response.readline(MAX_RESPONSE + 1)
                if not line:
                    break
                size += len(line)
                if size > MAX_RESPONSE or len(line) > MAX_RESPONSE:
                    raise ValueError('LAMQ response exceeds the 4 MiB limit')
                text = line.decode('utf8', 'replace').strip()
                if not text or text.startswith(':') or text.startswith('event:'):
                    continue
                if text.startswith('data:'):
                    text = text[5:].strip()
                    if not text:
                        continue
                if text == '[DONE]':
                    done = True
                    break
                data = json.loads(text)
                if not isinstance(data, dict):
                    raise ValueError('Unexpected LAMQ response.')
                message = _error_message(data)
                if message:
                    raise ValueError('LAMQ: ' + message[:300])
                choices = data.get('choices')
                if not isinstance(choices, list) or not choices:
                    continue
                choice = choices[0]
                if not isinstance(choice, dict):
                    raise ValueError('Unexpected LAMQ response.')
                delta = choice.get('delta')
                if isinstance(delta, dict):
                    if isinstance(delta.get('reasoning_content'), str) and delta['reasoning_content']:
                        saw_reasoning = True
                    elif isinstance(delta.get('reasoning'), str) and delta['reasoning']:
                        saw_reasoning = True
                    chunk = _content_text(delta.get('content'))
                    if chunk is None and 'content' in delta:
                        raise ValueError('Unexpected LAMQ response.')
                    if chunk:
                        parts.append(chunk)
                        if on_chunk is not None:
                            on_chunk(''.join(parts))
                else:
                    # Non-streaming JSON object from a server that ignored
                    # stream=true: one choices[0].message.content answer.
                    reply = choice.get('message')
                    if isinstance(reply, dict):
                        if isinstance(reply.get('reasoning_content'), str) and reply['reasoning_content']:
                            saw_reasoning = True
                        chunk = _content_text(reply.get('content'))
                        if chunk is None and 'content' in reply:
                            raise ValueError('Unexpected LAMQ response.')
                        if chunk:
                            parts.append(chunk)
                            if on_chunk is not None:
                                on_chunk(''.join(parts))
                        finished = True
                if choice.get('finish_reason') is not None:
                    finished = True
                if time.monotonic() > deadline:
                    raise ValueError('LAMQ chat exceeded its total time limit')
        finally:
            watchdog.cancel()
        if expired.is_set():
            raise ValueError('LAMQ chat exceeded its total time limit')
        if not done and not finished:
            raise ValueError('LAMQ stream ended before completion.')
        content = ''.join(parts)
        if not content.strip():
            if saw_reasoning:
                raise ValueError(
                    'LAMQ returned only reasoning, no answer: the output budget was spent '
                    'thinking. Raise the token budget, or lower the reasoning effort '
                    '(start the server with --reasoning-effort low/none, or set '
                    'GROVE_LAMQ_REASONING_EFFORT).')
            raise ValueError("LAMQ returned no answer.")
        return content.strip()
    except (socket.timeout, TimeoutError) as exc:
        raise ValueError(
            'LAMQ sent nothing for %d seconds at %s. The model may still be loading '
            'or streaming cold experts from disk (check the lamq serve terminal), or the '
            'answer is longer than the budget: raise GROVE_LAMQ_TIMEOUT, pick a smaller '
            'preset/model, or send a shorter question.' % (limit, _base_url(base))
        ) from exc
    except (ConnectionRefusedError, RemoteDisconnected) as exc:
        raise ValueError(
            'LAMQ is not accepting connections on %s. Start the server there with '
            '"lamq serve <model> --port %s" (add a capped preset such as --preset 4gb '
            'on tight-memory machines, or --host 0.0.0.0 with LAMQ_API_KEY set on the '
            'server for a LAN worker) and retry.' % (_base_url(base), base[2])
        ) from exc
    except (OSError, HTTPException, json.JSONDecodeError) as exc:
        if expired.is_set():
            raise ValueError('LAMQ chat exceeded its total time limit') from exc
        raise ValueError(
            "Cannot read LAMQ chat at %s. Check that lamq serve is running and "
            "the model id after lamq: matches its /v1/models list." % _base_url(base)
        ) from exc
    finally:
        conn.close()
