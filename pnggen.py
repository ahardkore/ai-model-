"""Dependency-free PNG generation (foundation audit #106).

``build_png`` encodes raw RGB rows into a valid PNG (signature, IHDR,
IDAT via stdlib ``zlib``, IEND; filter-0 scanlines, deterministic).
``pattern_png`` builds rows from a small spec — solid, checker, stripes,
or gradient fills over two colors — which is what the dashboard
``pngWrite`` action accepts (JSON in ``text``). ``write_png`` writes
mode 0600. This is generative imagery from parameters, not image
processing of existing files (the books pipeline's OpenCV path remains
the processing side); no text rendering, no fonts.
"""
import binascii
import hashlib
import io
import os
from pathlib import Path
import struct
import zlib

MAX_DIMENSION = 4096
MAX_PIXELS = 4_000_000
MAX_CELL = 1024
_SIGNATURE = b'\x89PNG\r\n\x1a\n'
_PATTERNS = ('solid', 'checker', 'stripes', 'gradient')


def _chunk(tag, data):
    return (struct.pack('>I', len(data)) + tag + data
            + struct.pack('>I', binascii.crc32(tag + data) & 0xFFFFFFFF))


def _check_color(value, name):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError('%s must be an [r, g, b] list.' % name)
    rgb = []
    for channel in value:
        if isinstance(channel, bool) or not isinstance(channel, int) \
                or not 0 <= channel <= 255:
            raise ValueError('%s channels must be integers 0-255.' % name)
        rgb.append(channel)
    return tuple(rgb)


def _check_dimension(value, name):
    if isinstance(value, bool) or not isinstance(value, int) \
            or not 1 <= value <= MAX_DIMENSION:
        raise ValueError('%s must be an integer between 1 and %d.' % (name, MAX_DIMENSION))
    return value


def build_png(width, height, rows):
    """Encode RGB rows (lists of [r, g, b] triples) as PNG bytes."""
    width = _check_dimension(width, 'width')
    height = _check_dimension(height, 'height')
    if width * height > MAX_PIXELS:
        raise ValueError('Image exceeds the pixel limit.')
    if not isinstance(rows, (list, tuple)) or len(rows) != height:
        raise ValueError('Rows must match the image height.')
    raw = bytearray()
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) != width:
            raise ValueError('Each row must have exactly width pixels.')
        raw.append(0)  # filter type None per scanline
        for pixel in row:
            raw += bytes(_check_color(pixel, 'pixel'))
    ihdr = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    return (_SIGNATURE + _chunk(b'IHDR', ihdr)
            + _chunk(b'IDAT', zlib.compress(bytes(raw), 9))
            + _chunk(b'IEND', b''))


def pattern_png(spec):
    """Build PNG bytes from {width, height, pattern, color, color2, cell}."""
    if not isinstance(spec, dict):
        raise ValueError('Image spec must be an object.')
    width = _check_dimension(spec.get('width', 256), 'width')
    height = _check_dimension(spec.get('height', 256), 'height')
    if width * height > MAX_PIXELS:
        raise ValueError('Image exceeds the pixel limit.')
    pattern = spec.get('pattern', 'solid')
    if pattern not in _PATTERNS:
        raise ValueError("Pattern must be one of 'solid', 'checker', 'stripes', 'gradient'.")
    color = _check_color(spec.get('color', [74, 111, 165]), 'color')
    color2 = _check_color(spec.get('color2', [255, 255, 255]), 'color2')
    cell = spec.get('cell', 16)
    if isinstance(cell, bool) or not isinstance(cell, int) or not 1 <= cell <= MAX_CELL:
        raise ValueError('cell must be an integer between 1 and %d.' % MAX_CELL)
    rows = []
    for y in range(height):
        row = []
        for x in range(width):
            if pattern == 'solid':
                row.append(color)
            elif pattern == 'checker':
                row.append(color if (x // cell + y // cell) % 2 == 0 else color2)
            elif pattern == 'stripes':
                row.append(color if (x // cell) % 2 == 0 else color2)
            else:  # gradient
                steps = max(1, width + height - 2)
                t = (x + y) / steps
                row.append(tuple(round(color[i] + (color2[i] - color[i]) * t)
                                 for i in range(3)))
        rows.append(row)
    return build_png(width, height, rows)


def _write_private(target,data):
    fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as stream:
        stream.write(data)
    try:os.chmod(target,0o600)
    except OSError:pass


def write_png(path, spec):
    """Write a PNG from a pattern spec to path (mode 0600); return its record."""
    data = pattern_png(spec)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    _write_private(target,data)
    return dict(name=target.name, size=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
                width=spec.get('width', 256), height=spec.get('height', 256),
                pattern=spec.get('pattern', 'solid'))
