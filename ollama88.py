"""Optional server-side Ollama chat adapter. No downloads or discovery requests.

The endpoint defaults to upstream Ollama on 127.0.0.1:11434. On a Pi 5
with a Hailo-10H AI HAT+ 2, language models are served by Hailo's
``hailo-ollama`` on 127.0.0.1:8000 instead; point Grove at it with
``GROVE_OLLAMA_PORT=8000`` (or ``GROVE_HAILO_LLM=1``), or let autonomous
mode choose it on its own when idle autonomy is allowed and the operator
has not declined (``GROVE_HAILO_LLM=0``). See docs/PI5_AI_HAT.md. The
host/port are read through ``hailo_hat`` so the defaulting logic lives
in one place.
"""

from http.client import HTTPConnection, HTTPException, RemoteDisconnected
import json
import os
import re
import socket
import threading
import time
from cpu_policy import inference_threads
import hailo_hat

MAX_RESPONSE = 1024 * 1024
# Time allowed between two parts of one reply, not for the whole reply: a cold
# model load can take minutes on a laptop, and a long answer is many chunks.
REQUEST_TIMEOUT = 600
DEFAULT_OUTPUT = 512
MIN_TIMEOUT = 30
MAX_TIMEOUT = 7200


def request_timeout():
    """Wait budget in seconds, from GROVE_OLLAMA_TIMEOUT when it is set."""
    raw = os.environ.get('GROVE_OLLAMA_TIMEOUT')
    if raw is None or not raw.strip():
        return REQUEST_TIMEOUT
    try:
        seconds = int(raw)
    except ValueError as error:
        raise ValueError('GROVE_OLLAMA_TIMEOUT must be %d–%d seconds' % (MIN_TIMEOUT, MAX_TIMEOUT)) from error
    if not MIN_TIMEOUT <= seconds <= MAX_TIMEOUT:
        raise ValueError('GROVE_OLLAMA_TIMEOUT must be %d–%d seconds' % (MIN_TIMEOUT, MAX_TIMEOUT))
    return seconds


def unload(tag):
    """Ask Ollama to unload a model now (keep_alive 0); True on HTTP 200.

    Killing the Ollama process tree also frees the RAM, but takes the server
    — and every loaded model, including the one chat is using — down with
    it. This is the graceful equivalent for models Grove was asked to use:
    the runner exits, the server stays up for the next request.
    """
    if not isinstance(tag, str) or not tag.strip():
        return False
    host, port = hailo_hat.ollama_endpoint()
    body = json.dumps(dict(model=tag, prompt='', stream=False, keep_alive=0)).encode()
    try:
        conn = HTTPConnection(host, port, timeout=10)
        try:
            conn.request('POST', '/api/generate', body, {'Content-Type': 'application/json'})
            response = conn.getresponse()
            response.read(65536)
            return response.status == 200
        finally:
            conn.close()
    except (OSError, HTTPException):
        return False


def _keep_alive_seconds(raw):
    """GROVE_OLLAMA_KEEP_ALIVE as seconds.

    Accepts plain seconds ('300') and Ollama duration strings ('90s',
    '5m', '1h30m') — the tight tier's own default is '5m', so chat must
    not reject the value Grove itself sets. Anything else is a ValueError.
    """
    text = raw.strip()
    if text.isdigit():
        return int(text)
    parts = re.findall(r'(\d+)([smh])', text)
    if not parts or ''.join(number + unit for number, unit in parts) != text:
        raise ValueError('not a keep-alive duration')
    return sum(int(number) * {'s': 1, 'm': 60, 'h': 3600}[unit]
               for number, unit in parts)


def complete(tag, question, policy, recent, context=8192, max_tokens=None, on_chunk=None):
    if not tag.strip():
        raise ValueError("Specify an installed model after ollama:")
    messages = [{"role": "system", "content": policy}] if policy else []
    for q, a in reversed(recent):
        messages.extend(
            [{"role": "user", "content": q}, {"role": "assistant", "content": a}]
        )
    messages.append({"role": "user", "content": question})
    # Always stream: Ollama then sends each part as it is ready, so the wait
    # limit applies to the gap between parts instead of to the whole answer.
    payload = dict(
        model=tag,
        messages=messages,
        stream=True,
        options=dict(num_ctx=int(context), num_thread=inference_threads(), temperature=0),
    )
    keep_alive = os.environ.get('GROVE_OLLAMA_KEEP_ALIVE')
    if keep_alive is not None and keep_alive.strip():
        try:
            seconds = _keep_alive_seconds(keep_alive)
        except ValueError as error:
            raise ValueError('GROVE_OLLAMA_KEEP_ALIVE must be 0–86400 seconds') from error
        if not 0 <= seconds <= 86400:
            raise ValueError('GROVE_OLLAMA_KEEP_ALIVE must be 0–86400 seconds')
        payload['keep_alive'] = seconds
    tokens = DEFAULT_OUTPUT if max_tokens is None else int(max_tokens)
    if not 1 <= tokens <= 4096:
        raise ValueError('Output budget must be between 1 and 4096 tokens')
    payload['options']['num_predict'] = tokens
    limit = request_timeout()
    host, port = hailo_hat.ollama_endpoint()
    conn = HTTPConnection(host, port, timeout=limit)
    try:
        conn.request(
            "POST",
            "/api/chat",
            json.dumps(payload).encode(),
            {"Content-Type": "application/json"},
        )
        # Keep our own reference: getresponse() drops conn.sock when the server closes.
        sock = conn.sock
        response = conn.getresponse()
        if response.status != 200:
            detail = response.read(4096).decode('utf8', 'replace')
            try:
                message = json.loads(detail).get('error')
            except (ValueError, AttributeError):
                message = None
            raise ValueError(f"Ollama: {message or detail.strip()[:200] or response.status}")
        parts, size, done = [], 0, False
        deadline = time.monotonic() + limit * 3
        # readline() blocks until a newline arrives, so a server that trickles bytes
        # without one could hold the reply far past the deadline. The watchdog closes
        # the socket at the deadline, which unblocks the read.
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
                    raise ValueError('Ollama response exceeds the 1 MiB limit')
                if not line.strip():
                    continue
                data = json.loads(line)
                if not isinstance(data, dict):
                    raise ValueError('Unexpected Ollama response.')
                if data.get('error'):
                    raise ValueError('Ollama: ' + str(data['error'])[:300])
                message = data.get('message')
                if message is not None and not isinstance(message, dict):
                    raise ValueError('Unexpected Ollama response.')
                chunk = message.get('content', '') if message else ''
                if not isinstance(chunk, str):
                    raise ValueError('Unexpected Ollama response.')
                if chunk:
                    parts.append(chunk)
                    if on_chunk is not None:
                        on_chunk(''.join(parts))
                if data.get('done') is True:
                    done = True
                    break
                if time.monotonic() > deadline:
                    raise ValueError('Ollama chat exceeded its total time limit')
        finally:
            watchdog.cancel()
        if expired.is_set():
            raise ValueError('Ollama chat exceeded its total time limit')
        if not done:
            raise ValueError('Ollama stream ended before completion.')
        content = ''.join(parts)
        if not content.strip():
            raise ValueError("Ollama returned no answer.")
        return content.strip()
    except (socket.timeout, TimeoutError) as exc:
        raise ValueError(
            f'Ollama sent nothing for {limit} seconds. A large model can still be loading '
            '(check "ollama ps"), or the answer is longer than the budget: raise '
            'GROVE_OLLAMA_TIMEOUT, pick a smaller model, or send a shorter question.'
        ) from exc
    except (ConnectionRefusedError, RemoteDisconnected) as exc:
        raise ValueError(
            'Ollama is not accepting connections on %s:%s. Start it '
            '(the Ollama app, or ollama serve; on a Hailo-10H hat, hailo-ollama) '
            'and retry.' % (host, port)
        ) from exc
    except (OSError, HTTPException, json.JSONDecodeError) as exc:
        if expired.is_set():
            raise ValueError('Ollama chat exceeded its total time limit') from exc
        raise ValueError(
            "Cannot read Ollama chat. Check ollama serve and ollama list on the Grove host."
        ) from exc
    finally:
        conn.close()
