"""Bounded reader for GGUF headers, and a llama.cpp memory estimate from them.

Standard library only. The reader looks at the metadata that sizes the
runtime memory of a model (block count, head counts, head dimensions, the
vocabulary size) and skips everything else without reading it. Tensors are
never read.

Every length the file declares is checked against the bytes actually left in
the file, and against a fixed cap, before anything is read or skipped. A
crafted header therefore cannot make this reader allocate more than a small,
bounded amount. Upstream Ollama issue ollama/ollama#16189 shows what happens
when a GGUF parser trusts those lengths.

The reader stops as soon as it has the fields the estimate needs, so it does
not validate the whole header. llama.cpp still refuses a malformed file at
load time. Supported versions are 2 and 3. Version 1 uses 32-bit counts and
is refused rather than guessed at.

The estimate is uncalibrated. Its terms are the exact file size (weights),
the KV cache for the requested context, a logits buffer, and a fixed runtime
allowance. Calibrate it on a Pi 5 before relying on it for more than refusal.
"""
import struct
from pathlib import Path

MIB = 1024 * 1024
MAGIC = b'GGUF'
SUPPORTED_VERSIONS = (2, 3)

MAX_KV_COUNT = 65536
MAX_KEY_BYTES = 1024
MAX_ARCHITECTURE_BYTES = 256
MAX_ARRAY_ELEMENTS = 16 * 1024 * 1024
MAX_LAYER_ARRAY = 4096
MAX_DIMENSION = 1 << 20
MAX_CONTEXT = 1 << 20

LOGITS_BATCH = 512
RUNTIME_BYTES = 128 * MIB
BYTES_PER_ELEMENT = {'f16': 2.0, 'q8_0': 34 / 32, 'q4_0': 18 / 32}

_SCALARS = {0: ('<B', 1), 1: ('<b', 1), 2: ('<H', 2), 3: ('<h', 2), 4: ('<I', 4),
            5: ('<i', 4), 6: ('<f', 4), 7: ('<?', 1), 10: ('<Q', 8), 11: ('<q', 8),
            12: ('<d', 8)}
_INT_TYPES = frozenset({0, 1, 2, 3, 4, 5, 10, 11})
_STRING = 8
_ARRAY = 9

# Dimension keys, as (tail after the architecture prefix).
_DIMENSIONS = ('block_count', 'embedding_length', 'attention.head_count',
               'attention.head_count_kv', 'attention.key_length',
               'attention.value_length')


class GGUFHeaderError(ValueError):
    """The file is not a GGUF header this reader will trust."""


class _Reader:
    """Bounded reads over an open file. Every move is checked against the size."""

    def __init__(self, handle, size):
        self.handle = handle
        self.size = size

    def remaining(self):
        return self.size - self.handle.tell()

    def take(self, count):
        if count < 0 or count > self.remaining():
            raise GGUFHeaderError('header field runs past the end of the file')
        data = self.handle.read(count)
        if len(data) != count:
            raise GGUFHeaderError('header is truncated')
        return data

    def skip(self, count):
        if count < 0 or count > self.remaining():
            raise GGUFHeaderError('header field runs past the end of the file')
        self.handle.seek(count, 1)

    def unpack(self, fmt):
        return struct.unpack(fmt, self.take(struct.calcsize(fmt)))[0]

    def string(self, limit):
        length = self.unpack('<Q')
        if length > limit:
            raise GGUFHeaderError('string of %d bytes exceeds the %d-byte limit' % (length, limit))
        return self.take(length)


def _skip_value(reader, value_type):
    if value_type == _STRING:
        reader.skip(reader.unpack('<Q'))
    elif value_type in _SCALARS:
        reader.skip(_SCALARS[value_type][1])
    elif value_type == _ARRAY:
        element_type = reader.unpack('<I')
        count = reader.unpack('<Q')
        _skip_array(reader, element_type, count)
    else:
        raise GGUFHeaderError('unknown metadata value type %d' % value_type)


def _skip_array(reader, element_type, count):
    if count > MAX_ARRAY_ELEMENTS:
        raise GGUFHeaderError('array of %d elements exceeds the %d-element limit'
                              % (count, MAX_ARRAY_ELEMENTS))
    if element_type == _ARRAY:
        raise GGUFHeaderError('nested arrays are not supported')
    if element_type == _STRING:
        # Every string element needs at least its 8-byte length prefix.
        if count > reader.remaining() // 8:
            raise GGUFHeaderError('array claims more elements than the file holds')
        for _ in range(count):
            reader.skip(reader.unpack('<Q'))
    elif element_type in _SCALARS:
        size = _SCALARS[element_type][1]
        if count > reader.remaining() // size:
            raise GGUFHeaderError('array claims more elements than the file holds')
        reader.skip(count * size)
    else:
        raise GGUFHeaderError('unknown array element type %d' % element_type)


def _int_array_max(reader, element_type, count):
    """Largest value in a small integer array (per-layer head counts)."""
    if element_type not in _INT_TYPES:
        raise GGUFHeaderError('dimension array holds a non-integer type')
    if count > MAX_LAYER_ARRAY:
        raise GGUFHeaderError('per-layer array of %d entries exceeds the limit' % count)
    fmt, size = _SCALARS[element_type]
    if count * size > reader.remaining():
        raise GGUFHeaderError('array claims more elements than the file holds')
    values = [struct.unpack(fmt, reader.take(size))[0] for _ in range(count)]
    return max(values) if values else None


def read_header(path):
    """Read the fields the estimate needs, with bounded reads.

    Returns a dict with ``version``, ``tensor_count``, ``kv_count``,
    ``architecture``, ``size`` (the file size, which is the weight bytes),
    ``n_vocab`` (the tokenizer vocabulary size, or None) and ``values`` (the
    dimension fields for the architecture, as ints).

    Raises GGUFHeaderError for anything it will not trust. Raises OSError when
    the file cannot be read.
    """
    path = Path(path)
    size = path.stat().st_size
    with path.open('rb') as handle:
        if handle.read(4) != MAGIC:
            raise GGUFHeaderError('not a GGUF file')
        reader = _Reader(handle, size)
        version = reader.unpack('<I')
        if version not in SUPPORTED_VERSIONS:
            raise GGUFHeaderError('GGUF version %d is not supported (2 and 3 are)' % version)
        tensor_count = reader.unpack('<Q')
        kv_count = reader.unpack('<Q')
        if kv_count > MAX_KV_COUNT:
            raise GGUFHeaderError('%d metadata entries exceed the %d limit' % (kv_count, MAX_KV_COUNT))

        architecture = None
        n_vocab = None
        found = {}
        for _ in range(kv_count):
            try:
                key = reader.string(MAX_KEY_BYTES).decode('utf-8')
            except UnicodeDecodeError:
                raise GGUFHeaderError('metadata key is not UTF-8')
            value_type = reader.unpack('<I')

            if key == 'general.architecture' and value_type == _STRING:
                try:
                    architecture = reader.string(MAX_ARCHITECTURE_BYTES).decode('utf-8')
                except UnicodeDecodeError:
                    raise GGUFHeaderError('architecture name is not UTF-8')
            elif key == 'tokenizer.ggml.tokens' and value_type == _ARRAY:
                element_type = reader.unpack('<I')
                count = reader.unpack('<Q')
                if count > MAX_DIMENSION:
                    raise GGUFHeaderError('vocabulary of %d entries is implausible' % count)
                n_vocab = count
                if architecture is not None and _complete(architecture, found, n_vocab):
                    break
                _skip_array(reader, element_type, count)
            else:
                prefix, _, tail = key.partition('.')
                wanted = tail in _DIMENSIONS and prefix not in ('general', 'tokenizer')
                if wanted and value_type in _INT_TYPES:
                    found[(prefix, tail)] = reader.unpack(_SCALARS[value_type][0])
                elif wanted and value_type == _ARRAY and tail.startswith('attention.head_count'):
                    element_type = reader.unpack('<I')
                    count = reader.unpack('<Q')
                    found[(prefix, tail)] = _int_array_max(reader, element_type, count)
                else:
                    _skip_value(reader, value_type)

            if architecture is not None and _complete(architecture, found, n_vocab):
                break

    values = {tail: value for (prefix, tail), value in found.items()
              if prefix == architecture and value is not None}
    return dict(version=version, tensor_count=tensor_count, kv_count=kv_count,
                architecture=architecture, size=size, n_vocab=n_vocab, values=values)


def _complete(architecture, found, n_vocab):
    """True once every field the estimate needs has been read."""
    if n_vocab is None:
        return False
    have = {tail for (prefix, tail), value in found.items()
            if prefix == architecture and value is not None}
    return 'block_count' in have and {'attention.head_count', 'attention.head_count_kv',
                                      'attention.key_length', 'attention.value_length',
                                      'embedding_length'} <= have


def _dimension(name, value):
    if type(value) is not int or not 1 <= value <= MAX_DIMENSION:
        raise GGUFHeaderError('%s=%r is implausible' % (name, value))
    return value


def estimate(info, n_ctx=1024, cache_type=None):
    """Estimate llama.cpp resident memory for one load, in bytes.

    ``cache_type`` is the KV cache type Grove sets (``q8_0``, ``q4_0``, ``f16``)
    or None for llama.cpp's default, which is f16. Raises GGUFHeaderError when
    a field the estimate needs is missing or implausible, and ValueError for
    an unknown cache type or context length.
    """
    if type(n_ctx) is not int or not 1 <= n_ctx <= MAX_CONTEXT:
        raise ValueError('context length must be 1 to %d tokens' % MAX_CONTEXT)
    name = cache_type or 'f16'
    if name not in BYTES_PER_ELEMENT:
        raise ValueError('unknown KV cache type %r' % (cache_type,))
    values = info.get('values') or {}
    if 'block_count' not in values:
        raise GGUFHeaderError('header does not give a block count')
    n_vocab = info.get('n_vocab')
    if n_vocab is None:
        raise GGUFHeaderError('header does not give a vocabulary size')

    layers = _dimension('block_count', values['block_count'])
    head = values.get('attention.head_count')
    embedding = values.get('embedding_length')
    if head is not None:
        head = _dimension('attention.head_count', head)
    kv_heads = values.get('attention.head_count_kv', head)
    if kv_heads is None:
        raise GGUFHeaderError('header does not give a KV head count')
    kv_heads = _dimension('attention.head_count_kv', kv_heads)
    if 'attention.key_length' in values:
        key_length = _dimension('attention.key_length', values['attention.key_length'])
    elif head and embedding:
        key_length = _dimension('embedding_length // head_count', embedding // head)
    else:
        raise GGUFHeaderError('header does not give a key length')
    if 'attention.value_length' in values:
        value_length = _dimension('attention.value_length', values['attention.value_length'])
    else:
        value_length = key_length
    n_vocab = _dimension('vocabulary', n_vocab)

    kv_bytes = int(n_ctx * layers * kv_heads * (key_length + value_length)
                   * BYTES_PER_ELEMENT[name] + 0.999)
    logits_bytes = min(n_ctx, LOGITS_BATCH) * n_vocab * 4
    weights_bytes = int(info['size'])
    total = weights_bytes + kv_bytes + logits_bytes + RUNTIME_BYTES
    return dict(architecture=info.get('architecture'), n_ctx=n_ctx, cache_type=name,
                layers=layers, kv_heads=kv_heads, key_length=key_length,
                value_length=value_length, vocabulary=n_vocab,
                weights_bytes=weights_bytes, kv_cache_bytes=kv_bytes,
                logits_bytes=logits_bytes, runtime_bytes=RUNTIME_BYTES,
                total_bytes=total)
