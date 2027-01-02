"""Speculative decoding for the GGUF worker: prompt lookup or a small draft model.

Off by default. ``GROVE_GGUF_SPECULATIVE`` selects:

* ``off`` (default): ordinary decoding.
* ``lookup``: prompt-lookup decoding. No second model. Drafts are copied from
  earlier text in the same context, so it helps most when the reply repeats
  the input (editing, quoting, code changes).
* ``draft``: a small draft model (``GROVE_GGUF_DRAFT_MODEL``, a .gguf file)
  proposes tokens that the main model checks in one pass.

Both modes keep the main model's output unchanged under greedy decoding; only
the speed changes. ``GROVE_GGUF_SPECULATIVE_TOKENS`` sets how many tokens are
proposed per step (1 to 16, default 4).

Cost: llama-cpp-python turns on full-vocabulary logits whenever a draft is set.
That buffer is context length times vocabulary size times 4 bytes, so a model
with a large vocabulary can cost a lot of RAM. ``plan`` refuses speculation when
that buffer is above ``SCORE_LIMIT_MIB`` and records why.

Acceptance is measured against the tokens that were actually emitted, not
estimated from pass counts. A draft token counts as accepted when it equals the
token emitted at that position. Only positions the generation reached are
compared.
"""
import json
import os
import time
from pathlib import Path

MODES = ('off', 'lookup', 'draft')
DEFAULT_TOKENS = 4
MAX_TOKENS = 16
MAX_DRAFT_BYTES = 512 * 1024 * 1024
SCORE_LIMIT_MIB = 256
DRAFT_OVERHEAD_MIB = 64
DRAFT_BATCH = 512
LOG_LIMIT = 1024 * 1024
MIB = 1024 * 1024


def _tokens(env):
    raw = str(env.get('GROVE_GGUF_SPECULATIVE_TOKENS', '')).strip()
    if not raw:
        return DEFAULT_TOKENS
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_TOKENS
    return value if 1 <= value <= MAX_TOKENS else DEFAULT_TOKENS


def plan(model, n_ctx, env=None):
    """Decide the mode for one worker. Returns a dict the parent passes to the worker.

    Never raises: any problem turns speculation off (or to lookup) and says why.
    ``extra_mib`` is the address-space cap the parent must add for this mode.
    """
    env = os.environ if env is None else env
    requested = str(env.get('GROVE_GGUF_SPECULATIVE', 'off')).strip().casefold() or 'off'
    off = dict(mode='off', draft=None, tokens=DEFAULT_TOKENS, extra_mib=0, reason=None)
    if requested not in MODES:
        return dict(off, reason='unknown mode %r; speculation is off' % requested[:20])
    if requested == 'off':
        return off
    tokens = _tokens(env)
    try:
        import gguf_header
        info = gguf_header.read_header(model)
        n_vocab = int(info.get('n_vocab') or 0)
    except Exception as error:
        return dict(off, reason='model header unreadable (%s); speculation is off' % str(error)[:120])
    if n_vocab <= 0:
        return dict(off, reason='model header gives no vocabulary size; speculation is off')
    scores_mib = (int(n_ctx) * n_vocab * 4 + MIB - 1) // MIB
    if scores_mib > SCORE_LIMIT_MIB:
        return dict(off, reason='full logits for this context need %d MiB (limit %d); '
                    'use a shorter context or a smaller vocabulary' % (scores_mib, SCORE_LIMIT_MIB))
    extra = scores_mib
    mode, draft, reason = requested, None, None
    if requested == 'draft':
        path = str(env.get('GROVE_GGUF_DRAFT_MODEL', '')).strip()
        candidate = Path(path) if path else None
        if candidate is None or candidate.suffix.casefold() != '.gguf' or not candidate.is_file():
            mode, reason = 'lookup', 'draft model not found; using prompt lookup'
        elif candidate.stat().st_size > MAX_DRAFT_BYTES:
            mode, reason = 'lookup', 'draft model exceeds 512 MiB; using prompt lookup'
        else:
            try:
                draft_info = gguf_header.read_header(str(candidate))
                draft_vocab = int(draft_info.get('n_vocab') or 0)
            except Exception:
                draft_vocab = 0
            if draft_vocab <= 0:
                mode, reason = 'lookup', 'draft model header unreadable; using prompt lookup'
            else:
                draft = str(candidate)
                extra += candidate.stat().st_size // MIB + (DRAFT_BATCH * draft_vocab * 4) // MIB + DRAFT_OVERHEAD_MIB
    return dict(mode=mode, draft=draft, tokens=tokens, extra_mib=extra, reason=reason)


def _draft_from(engine, tokens, input_ids):
    """Greedy continuation of up to ``tokens`` tokens from a smaller engine."""
    import numpy as np
    out = []
    gen = engine.generate(input_ids.tolist(), temp=0.0, reset=True)
    try:
        for token in gen:
            out.append(token)
            if len(out) >= tokens:
                break
    finally:
        gen.close()
    return np.array(out, dtype=np.intc)


class _SmallModelDraft:
    def __init__(self, engine, tokens):
        self.engine, self.tokens = engine, tokens

    def __call__(self, input_ids, **kwargs):
        return _draft_from(self.engine, self.tokens, input_ids)


def build_draft(mode, draft_path, tokens, n_ctx, threads):
    """The object passed as ``draft_model`` to Llama, or None for ordinary decoding."""
    if mode == 'off':
        return None
    from llama_cpp.llama_speculative import LlamaPromptLookupDecoding
    if mode == 'lookup' or not draft_path:
        return Recorder(LlamaPromptLookupDecoding(num_pred_tokens=tokens))
    from llama_cpp import Llama
    small = Llama(model_path=draft_path, n_ctx=int(n_ctx), n_threads=threads,
                  n_threads_batch=threads, verbose=False)
    return Recorder(_SmallModelDraft(small, tokens))


class Recorder:
    """Wraps a draft object and remembers each proposal with its context length."""

    def __init__(self, inner):
        self.inner = inner
        self.records = []

    def __call__(self, input_ids, **kwargs):
        proposal = self.inner(input_ids, **kwargs)
        self.records.append((len(input_ids), [int(token) for token in proposal]))
        return proposal


def score(records, prompt_len, emitted):
    """(accepted, compared) for proposals checked against the emitted tokens."""
    compared = accepted = 0
    for context_len, proposal in records:
        start = context_len - prompt_len
        for offset, token in enumerate(proposal):
            position = start + offset
            if position >= len(emitted):
                break
            compared += 1
            if emitted[position] != token:
                break
            accepted += 1
    return accepted, compared


class Speculation:
    """Instruments one loaded engine: records emitted tokens and proposals per request."""

    def __init__(self, engine, draft, mode, model_name, draft_name, log_path=None):
        self.engine, self.draft, self.mode = engine, draft, mode
        self.model_name, self.draft_name = model_name, draft_name
        self.log_path = Path(log_path) if log_path else None
        self.totals = dict(requests=0, compared=0, accepted=0, emitted=0)
        self._prompt_len = None
        self._emitted = []
        if draft is not None:
            self._wrap(engine)

    def _wrap(self, engine):
        original = engine.generate

        def generate(tokens, *args, **kwargs):
            self._prompt_len = len(tokens)
            self._emitted = []
            for token in original(tokens, *args, **kwargs):
                self._emitted.append(int(token))
                yield token

        engine.generate = generate

    def begin(self):
        if self.draft is not None:
            self.draft.records.clear()

    def finish(self):
        if self.draft is None or self._prompt_len is None:
            return None
        accepted, compared = score(self.draft.records, self._prompt_len, self._emitted)
        emitted = len(self._emitted)
        self.totals['requests'] += 1
        self.totals['compared'] += compared
        self.totals['accepted'] += accepted
        self.totals['emitted'] += emitted
        line = dict(at=time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime()), mode=self.mode,
                    model=self.model_name, draft=self.draft_name, emitted=emitted,
                    compared=compared, accepted=accepted,
                    rate=round(accepted / compared, 3) if compared else None)
        self._log(line)
        self._prompt_len = None
        return line

    def _log(self, line):
        if self.log_path is None:
            return
        try:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            if self.log_path.exists() and self.log_path.stat().st_size > LOG_LIMIT:
                return
            with self.log_path.open('a', encoding='utf8') as output:
                output.write(json.dumps(line) + '\n')
        except OSError:
            pass
