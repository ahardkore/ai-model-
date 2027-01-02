"""Bounded resident GGUF RPC. Only allowlisted operations cross the boundary.

No pickle, executable requests or model-selected commands. Linux subprocess
limits are defense in depth, not a security sandbox for hostile model files.
"""
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import threading
from worker import Worker

MAX_FRAME = 16 * 1024 * 1024
DEFAULT_MEMORY_MIB = 2048


def _kv_cache_type():
    """KV cache quantisation for llama.cpp, when one is in force.

    GROVE_GGUF_CACHE_TYPE (q8_0/q4_0/f16) wins; an unrecognised value is
    ignored rather than failing the load. With no operator value the
    pi5-4gb tight tier defaults to q8_0, which halves KV RAM versus
    fp16 — hundreds of MiB at long contexts on this board.
    """
    raw = str(os.environ.get('GROVE_GGUF_CACHE_TYPE', '')).strip().casefold()
    if raw in ('q8_0', 'q4_0', 'f16'):
        return raw
    if raw:
        return None
    import low_power
    return 'q8_0' if low_power.tight() else None


def default_memory_mib():
    """Address-space cap for a GGUF worker when the caller does not pin one.

    GROVE_GGUF_MEMORY_MIB (validated to 128 MiB–16 GiB) wins; the
    pi5-4gb tight profile sizes it dynamically from free RAM
    (1024–2048 MiB; see low_power.tight_gguf_cap_mib). Invalid values fall back
    to the general 2048 MiB default rather than failing the load.
    """
    import low_power
    raw = os.environ.get('GROVE_GGUF_MEMORY_MIB')
    if raw is not None and str(raw).strip():
        try:
            value = int(raw)
        except (TypeError, ValueError):
            return DEFAULT_MEMORY_MIB
        return value if 128 <= value <= 16384 else DEFAULT_MEMORY_MIB
    if low_power.tight():
        return low_power.tight_gguf_cap_mib()
    return DEFAULT_MEMORY_MIB


class _Logits:
    def __init__(self, worker):
        self.worker = worker

    def __getitem__(self, index):
        return self.worker._request('logit', int(index))


class _Context:
    def __init__(self, worker):
        self.worker = worker

    def get_logits(self):
        return _Logits(self.worker)


class GGUFWorker(Worker):
    def __init__(self, model, n_ctx=1024, timeout=120, memory_mib=None):
        if memory_mib is None:
            memory_mib = default_memory_mib()
        import grove_speculation
        self.speculation = grove_speculation.plan(model, n_ctx)
        memory_mib += self.speculation['extra_mib']
        self.timeout, self.closed = timeout, False
        self._lock = threading.Lock()
        self._ctx = _Context(self)
        self.proc = subprocess.Popen([sys.executable, str(Path(__file__).resolve()),
                                      str(model), str(n_ctx), str(memory_mib), str(os.getpid()),
                                      self.speculation['mode'], self.speculation['draft'] or '-',
                                      str(self.speculation['tokens'])],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL)
        try:
            ready = json.loads(self._read())
            if ready.get('error'):
                raise ValueError(ready['error'])
        except BaseException:
            self.close()
            raise

    def _request(self, operation, *args, **kwargs):
        with self._lock:
            if self.closed:
                raise ValueError('GGUF worker stopped; retry to reload the model')
            data = json.dumps(dict(op=operation, args=args, kwargs=kwargs)).encode()
            if len(data) > MAX_FRAME:
                raise ValueError('GGUF request exceeds frame limit')
            try:
                self._write(struct.pack('<I', len(data)) + data)
                result = json.loads(self._read())
            except (OSError, ValueError, RuntimeError, TimeoutError):
                self.close()
                raise ValueError('GGUF inference failed or timed out; retry to reload the model') from None
            if 'handoff' in result:
                from chat_routing import Handoff
                raise Handoff(result['handoff'], result.get('reason', ''))
            if 'error' in result:
                raise ValueError(result['error'])
            return result['value']

    def cancel(self):
        # Interrupt even while another thread is blocked reading a native call.
        if self.proc.poll() is None:
            self.proc.kill()

    def speculation_totals(self):
        return self._request('speculation')

    def tokenize(self, text, **kwargs):
        return self._request('tokenize', list(text), **kwargs)

    def detokenize(self, tokens, **kwargs):
        return bytes(self._request('detokenize', tokens, **kwargs))

    def n_ctx(self):
        return self._request('n_ctx')

    def reset(self):
        return self._request('reset')

    def eval(self, tokens):
        return self._request('eval', tokens)

    def __call__(self, *args, **kwargs):
        return self._request('call', *args, **kwargs)

    def create_chat_completion(self, **kwargs):
        return self._request('chat', **kwargs)


def streamed(iterator, chat):
    from chat_routing import observe
    parts, size = [], 0
    try:
        for event in iterator:
            choices = event.get('choices') if isinstance(event, dict) else None
            choice = choices[0] if isinstance(choices, list) and choices and isinstance(choices[0], dict) else {}
            if chat:
                delta = choice.get('delta')
                chunk = delta.get('content', '') if isinstance(delta, dict) else ''
            else:
                chunk = choice.get('text', '')
            if not isinstance(chunk, str):
                continue
            if chunk:
                parts.append(chunk)
                size += len(chunk)
                if size > 1024*1024:
                    raise ValueError('GGUF response exceeds frame limit')
                observe(''.join(parts))
    finally:
        close = getattr(iterator, 'close', None)
        if close:
            close()
    content = ''.join(parts)
    return {'choices':[{'message':{'content':content}}]} if chat else {'choices':[{'text':content}]}


def serve(engine, source, output, speculation=None):
    def send(value):
        data = json.dumps(value).encode()
        if len(data) > MAX_FRAME:
            data = b'{"error":"GGUF response exceeds frame limit"}'
        output.write(struct.pack('<I', len(data)) + data)
        output.flush()
    send({'ready': True})
    while True:
        header = source.read(4)
        if not header:
            return
        if len(header) != 4:
            return
        length, = struct.unpack('<I', header)
        if length > MAX_FRAME:
            return
        data = source.read(length)
        if len(data) != length:
            return
        try:
            request = json.loads(data)
            op, args, kwargs = request['op'], request['args'], request['kwargs']
            handoff = kwargs.pop('grove_handoff', False)
            if type(handoff) is not bool:
                raise ValueError('Invalid GGUF handoff flag')
            if op in ('call', 'chat') and speculation is not None:
                speculation.begin()
            if op == 'tokenize':
                value = engine.tokenize(bytes(args[0]), **kwargs)
            elif op == 'detokenize':
                value = list(engine.detokenize(*args, **kwargs))
            elif op == 'call':
                if handoff:
                    kwargs['stream'] = True
                    value = streamed(engine(*args, **kwargs), False)
                else:
                    value = engine(*args, **kwargs)
            elif op == 'chat':
                if handoff:
                    kwargs['stream'] = True
                    value = streamed(engine.create_chat_completion(**kwargs), True)
                else:
                    value = engine.create_chat_completion(**kwargs)
            elif op == 'logit':
                index = args[0]
                if not 0 <= index < engine.n_vocab():
                    raise ValueError('Invalid logit index')
                value = float(engine._ctx.get_logits()[index])
            elif op in ('n_ctx', 'reset', 'eval'):
                value = getattr(engine, op)(*args, **kwargs)
            elif op == 'speculation':
                value = dict(speculation.totals, mode=speculation.mode) if speculation else dict(mode='off')
            else:
                raise ValueError('Unsupported GGUF operation')
            if op in ('call', 'chat') and speculation is not None:
                speculation.finish()
            send({'value': value})
        except Exception as error:
            from chat_routing import Handoff
            if isinstance(error, Handoff):
                data = {'handoff': error.partial}
                if error.reason:
                    data['reason'] = error.reason
                send(data)
            else:
                send({'error': str(error)[:1000]})


def _apply_memory_limit(limit_bytes):
    """Best-effort GGUF worker address-space cap, where the platform has one.

    Windows has no ``resource`` module or RLIMIT_AS; there the worker is
    bounded by the parent's frame limits and the model's own footprint
    instead of dying on import before the model is even opened (which made
    every GGUF load fail on Windows). Returns True when a limit was applied.
    """
    try:
        import resource
    except ImportError:
        return False
    try:
        resource.setrlimit(resource.RLIMIT_AS, (limit_bytes, limit_bytes))
    except (OSError, ValueError):
        return False
    return True


def main():
    from cpu_policy import configure_cpu_threads, inference_threads
    configure_cpu_threads()
    model, context, memory, parent = sys.argv[1:5]
    extra = sys.argv[5:8]
    mode, draft, tokens = extra + ['off', '-', '4'][len(extra):]
    from job_supervisor import worker_parent_death
    worker_parent_death(int(parent))
    _apply_memory_limit(int(memory) * 1024**2)
    # Keep native/library stdout away from the framing channel.
    with os.fdopen(os.dup(sys.stdout.fileno()), 'wb') as output:
        os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
        try:
            from llama_cpp import Llama
            kwargs = dict(model_path=model, n_ctx=int(context), n_threads=inference_threads(),
                          n_threads_batch=inference_threads(), verbose=False)
            import grove_speculation
            draft_path = None if draft == '-' else draft
            draft_model = grove_speculation.build_draft(mode, draft_path, int(tokens), int(context),
                                                        inference_threads())
            if draft_model is not None:
                kwargs['draft_model'] = draft_model
            cache_type = _kv_cache_type()
            if cache_type:
                kwargs.update(type_k=cache_type, type_v=cache_type)
            try:
                engine = Llama(**kwargs)
            except TypeError:
                # Older llama-cpp-python without KV cache-type support:
                # retry with fp16 KV rather than failing the load.
                kwargs.pop('type_k', None)
                kwargs.pop('type_v', None)
                engine = Llama(**kwargs)
            speculation = None
            if draft_model is not None:
                speculation = grove_speculation.Speculation(
                    engine, draft_model, mode, os.path.basename(model),
                    os.path.basename(draft_path) if draft_path else None,
                    log_path=os.environ.get('GROVE_GGUF_SPECULATION_LOG') or
                    Path(__file__).resolve().parent / 'grove-data' / 'speculation-log.jsonl')
            serve(engine, sys.stdin.buffer, output, speculation)
        except Exception as error:
            data = json.dumps({'error': 'Cannot load GGUF model: ' + str(error)[:800]}).encode()
            output.write(struct.pack('<I', len(data)) + data)
            output.flush()


if __name__ == '__main__':
    main()
