"""Pure-Python MessagePack codec (foundation audit #7, partial).

A bounded subset of the MessagePack binary format (``dumps``/``loads``)
for JSON-like values — None, booleans, ints, floats, strings, bytes,
lists/tuples, and dicts with scalar keys — with no third-party dependency.
Encoding rejects out-of-range integers, non-finite structure growth beyond
a depth cap, and non-scalar dict keys. Decoding is strict: truncated
input, trailing bytes, unsupported extension types, invalid UTF-8, and
oversized inputs are all ``ValueError``, never partial results. Tuples
decode as lists (as in JSON). This is a library for future compact LAN /
storage formats; nothing in Grove silently switches wire formats to it.
"""
import math
import struct

MAX_INPUT_BYTES = 16 * 1024 * 1024
MAX_DEPTH = 100

_INT64_MIN = -(2 ** 63)
_UINT64_MAX = 2 ** 64 - 1


def _encode_int(value, out):
    if 0 <= value <= 0x7f:
        out.append(value)
    elif -32 <= value < 0:
        out.append(0xe0 | (value & 0x1f))
    elif 0 <= value <= 0xff:
        out += b'\xcc' + bytes((value,))
    elif 0 <= value <= 0xffff:
        out += b'\xcd' + struct.pack('>H', value)
    elif 0 <= value <= 0xffffffff:
        out += b'\xce' + struct.pack('>I', value)
    elif 0 <= value <= _UINT64_MAX:
        out += b'\xcf' + struct.pack('>Q', value)
    elif -128 <= value < 0:
        out += b'\xd0' + struct.pack('>b', value)
    elif -32768 <= value < 0:
        out += b'\xd1' + struct.pack('>h', value)
    elif -2 ** 31 <= value < 0:
        out += b'\xd2' + struct.pack('>i', value)
    elif _INT64_MIN <= value < 0:
        out += b'\xd3' + struct.pack('>q', value)
    else:
        raise ValueError('Integer out of MessagePack range: %d' % value)


def _encode_str_header(length, out):
    if length < 32:
        out.append(0xa0 | length)
    elif length <= 0xff:
        out += b'\xd9' + bytes((length,))
    elif length <= 0xffff:
        out += b'\xda' + struct.pack('>H', length)
    else:
        out += b'\xdb' + struct.pack('>I', length)


def _encode_bin_header(length, out):
    if length <= 0xff:
        out += b'\xc4' + bytes((length,))
    elif length <= 0xffff:
        out += b'\xc5' + struct.pack('>H', length)
    else:
        out += b'\xc6' + struct.pack('>I', length)


def _encode(value, out, depth):
    if depth > MAX_DEPTH:
        raise ValueError('Value nested too deeply for MessagePack encoding.')
    if value is None:
        out.append(0xc0)
    elif value is True:
        out.append(0xc3)
    elif value is False:
        out.append(0xc2)
    elif isinstance(value, int):
        _encode_int(value, out)
    elif isinstance(value, float):
        out += b'\xcb' + struct.pack('>d', value)
    elif isinstance(value, str):
        raw = value.encode('utf-8')  # surrogates raise UnicodeEncodeError (a ValueError)
        _encode_str_header(len(raw), out)
        out += raw
    elif isinstance(value, (bytes, bytearray)):
        raw = bytes(value)
        _encode_bin_header(len(raw), out)
        out += raw
    elif isinstance(value, (list, tuple)):
        size = len(value)
        if size < 16:
            out.append(0x90 | size)
        elif size <= 0xffff:
            out += b'\xdc' + struct.pack('>H', size)
        else:
            out += b'\xdd' + struct.pack('>I', size)
        for item in value:
            _encode(item, out, depth + 1)
    elif isinstance(value, dict):
        size = len(value)
        if size < 16:
            out.append(0x80 | size)
        elif size <= 0xffff:
            out += b'\xde' + struct.pack('>H', size)
        else:
            out += b'\xdf' + struct.pack('>I', size)
        for key, item in value.items():
            if not (key is None or isinstance(key, (bool, int, float, str, bytes, bytearray))
                    or isinstance(key, float)):
                raise ValueError('MessagePack dict keys must be scalars.')
            _encode(key, out, depth + 1)
            _encode(item, out, depth + 1)
    else:
        raise ValueError('Unsupported type for MessagePack encoding: %s' % type(value).__name__)


def dumps(value):
    """Encode a JSON-like value to MessagePack bytes."""
    out = bytearray()
    _encode(value, out, 0)
    return bytes(out)


class _Decoder:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def _take(self, count):
        end = self.pos + count
        if end > len(self.data):
            raise ValueError('Truncated MessagePack data.')
        chunk = self.data[self.pos:end]
        self.pos = end
        return chunk

    def _byte(self):
        return self._take(1)[0]

    def _unpack(self, fmt):
        return struct.unpack(fmt, self._take(struct.calcsize(fmt)))[0]

    def value(self, depth):
        if depth > MAX_DEPTH:
            raise ValueError('MessagePack data nested too deeply.')
        prefix = self._byte()
        if prefix <= 0x7f:
            return prefix
        if prefix >= 0xe0:
            return prefix - 0x100
        if 0xa0 <= prefix <= 0xbf:
            return self._str(prefix & 0x1f)
        if 0x90 <= prefix <= 0x9f:
            return self._array(prefix & 0x0f, depth)
        if 0x80 <= prefix <= 0x8f:
            return self._map(prefix & 0x0f, depth)
        if prefix == 0xc0:
            return None
        if prefix == 0xc2:
            return False
        if prefix == 0xc3:
            return True
        if prefix == 0xca:
            return self._unpack('>f')
        if prefix == 0xcb:
            return self._unpack('>d')
        if prefix == 0xcc:
            return self._byte()
        if prefix == 0xcd:
            return self._unpack('>H')
        if prefix == 0xce:
            return self._unpack('>I')
        if prefix == 0xcf:
            return self._unpack('>Q')
        if prefix == 0xd0:
            return self._unpack('>b')
        if prefix == 0xd1:
            return self._unpack('>h')
        if prefix == 0xd2:
            return self._unpack('>i')
        if prefix == 0xd3:
            return self._unpack('>q')
        if prefix == 0xc4:
            return self._bytes(self._byte())
        if prefix == 0xc5:
            return self._bytes(self._unpack('>H'))
        if prefix == 0xc6:
            return self._bytes(self._unpack('>I'))
        if prefix == 0xd9:
            return self._str(self._byte())
        if prefix == 0xda:
            return self._str(self._unpack('>H'))
        if prefix == 0xdb:
            return self._str(self._unpack('>I'))
        if prefix == 0xdc:
            return self._array(self._unpack('>H'), depth)
        if prefix == 0xdd:
            return self._array(self._unpack('>I'), depth)
        if prefix == 0xde:
            return self._map(self._unpack('>H'), depth)
        if prefix == 0xdf:
            return self._map(self._unpack('>I'), depth)
        raise ValueError('Unsupported MessagePack prefix 0x%02x (extensions are not supported).' % prefix)

    def _str(self, length):
        raw = self._take(length)
        try:
            return raw.decode('utf-8')
        except UnicodeDecodeError as exc:
            raise ValueError('Invalid UTF-8 in MessagePack string.') from exc

    def _bytes(self, length):
        return bytes(self._take(length))

    def _array(self, size, depth):
        return [self.value(depth + 1) for _ in range(size)]

    def _map(self, size, depth):
        out = {}
        for _ in range(size):
            key = self.value(depth + 1)
            if isinstance(key, (list, dict)):
                raise ValueError('MessagePack dict key is not a scalar.')
            out[key] = self.value(depth + 1)
        return out


def loads(data):
    """Decode MessagePack bytes to a value; strict about trailing/truncated data."""
    if isinstance(data, (bytearray, memoryview)):
        data = bytes(data)
    if not isinstance(data, bytes):
        raise ValueError('MessagePack data must be bytes.')
    if len(data) > MAX_INPUT_BYTES:
        raise ValueError('MessagePack data exceeds the size limit.')
    decoder = _Decoder(data)
    try:
        result = decoder.value(0)
    except RecursionError as exc:
        raise ValueError('MessagePack data nested too deeply.') from exc
    if decoder.pos != len(data):
        raise ValueError('Trailing bytes after MessagePack value.')
    return result
