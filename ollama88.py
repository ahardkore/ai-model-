"""Optional server-side Ollama chat adapter. No downloads or discovery requests."""

from http.client import HTTPConnection, HTTPException
import json
import os
import socket
import threading
from cpu_policy import inference_threads

MAX_RESPONSE = 1024 * 1024
REQUEST_TIMEOUT = 180
DEFAULT_OUTPUT = 512


def complete(tag, question, policy, recent, context=8192, max_tokens=None, on_chunk=None):
    if not tag.strip():
        raise ValueError("Specify an installed model after ollama:")
    messages = [{"role": "system", "content": policy}] if policy else []
    for q, a in reversed(recent):
        messages.extend(
            [{"role": "user", "content": q}, {"role": "assistant", "content": a}]
        )
    messages.append({"role": "user", "content": question})
    payload = dict(
        model=tag,
        messages=messages,
        stream=on_chunk is not None,
        options=dict(num_ctx=int(context), num_thread=inference_threads(), temperature=0),
    )
    keep_alive = os.environ.get('GROVE_OLLAMA_KEEP_ALIVE')
    if keep_alive is not None:
        try:
            seconds = int(keep_alive)
        except ValueError as error:
            raise ValueError('GROVE_OLLAMA_KEEP_ALIVE must be 0–86400 seconds') from error
        if not 0 <= seconds <= 86400:
            raise ValueError('GROVE_OLLAMA_KEEP_ALIVE must be 0–86400 seconds')
        payload['keep_alive'] = seconds
    tokens = DEFAULT_OUTPUT if max_tokens is None else int(max_tokens)
    if not 1 <= tokens <= 4096:
        raise ValueError('Output budget must be between 1 and 4096 tokens')
    payload['options']['num_predict'] = tokens
    conn = HTTPConnection("127.0.0.1", 11434, timeout=REQUEST_TIMEOUT)
    response_socket = [None]
    expired = threading.Event()
    def expire():
        expired.set()
        sock = conn.sock or response_socket[0]
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        conn.close()
    timer = threading.Timer(REQUEST_TIMEOUT, expire)
    timer.daemon = True
    timer.start()
    try:
        conn.request(
            "POST",
            "/api/chat",
            json.dumps(payload).encode(),
            {"Content-Type": "application/json"},
        )
        response = conn.getresponse()
        # Capture the response socket too: HTTPConnection may detach it when
        # the peer advertises Connection: close.
        if conn.sock is None and getattr(response, 'fp', None) is not None:
            raw = getattr(response.fp, 'raw', None)
            response_socket[0] = getattr(raw, '_sock', None)
        if expired.is_set():
            raise ValueError('Ollama chat exceeded its total time limit')
        if on_chunk is not None and response.status == 200:
            parts, size, done = [], 0, False
            while True:
                line = response.readline(MAX_RESPONSE + 1)
                if expired.is_set():
                    raise ValueError('Ollama chat exceeded its total time limit')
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
                    raise ValueError('Ollama: '+str(data['error'])[:300])
                message = data.get('message')
                if message is not None and not isinstance(message, dict):
                    raise ValueError('Unexpected Ollama response.')
                chunk = message.get('content', '') if message else ''
                if not isinstance(chunk, str):
                    raise ValueError('Unexpected Ollama response.')
                if chunk:
                    parts.append(chunk)
                    on_chunk(''.join(parts))
                if data.get('done') is True:
                    done = True
                    break
            if not done:
                raise ValueError('Ollama stream ended before completion.')
            content = ''.join(parts)
        else:
            raw_data = response.read(MAX_RESPONSE + 1)
            if expired.is_set():
                raise ValueError('Ollama chat exceeded its total time limit')
            if len(raw_data) > MAX_RESPONSE:
                raise ValueError('Ollama response exceeds the 1 MiB limit')
            data = json.loads(raw_data)
            if not isinstance(data, dict):
                raise ValueError("Unexpected Ollama response.")
            if response.status != 200 or data.get("error"):
                raise ValueError(f"Ollama: {data.get('error') or response.status}")
            message = data.get("message")
            content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Ollama returned no answer.")
        return content.strip()
    except (OSError, HTTPException, json.JSONDecodeError) as exc:
        raise ValueError(
            "Cannot read Ollama chat. Check ollama serve and ollama list on the Grove host."
        ) from exc
    finally:
        timer.cancel()
        conn.close()
